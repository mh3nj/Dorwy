"""Compatibility, Migration & Long-Term Sustainability (Part 17).

"Users own their data. Software versions change. User knowledge
should survive." Almost everything this part asks for already exists
somewhere in this codebase — database migrations are already
versioned and tracked (`db/migrator.py`), import already has a real
dry run and conflict resolution (Part 15), a "Recovery Test" already
means opening a backup and proving it's usable
(`health.service.validate_backup`, Part 14). This module is the
genuinely new part: an explicit, user-facing *Migration Center* built
on top of those pieces — preview before running, an optional safety
backup, a real report afterward — plus the handful of things nothing
else covers yet: plugin version-range compatibility, a deprecation
registry, and one place that answers "what version of everything is
this library on."

No new tables. `schema_migrations` (created lazily by
`db/migrator.py`) already tracks migration history, and Part 16's
`recovery_history` already has exactly the shape a migration report
needs — one more `action_type` value, not a new table.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from dorwy.db import migrator
from dorwy.jobs import resources as resources_service
from dorwy.logs import service as logs_service
from dorwy.plugins.manifest import SUPPORTED_SDK_VERSIONS
from dorwy.portability.service import PACKAGE_FORMAT_VERSION
from dorwy.settings import service as settings_service
from dorwy.version import DORWY_VERSION

# Part 17: DEPRECATION POLICY — "Deprecated features should remain
# functional for a reasonable transition period. Users should receive
# clear warnings before permanent removal." Empty in this build: it's
# a first release, nothing has been deprecated yet. The mechanism
# itself is real and tested (see test_migration.py), not a stub — a
# future removal adds one entry here (`{"setting_key": "why it's going
# away and what replaces it"}`) and `list_deprecated_settings_in_use`
# starts surfacing it immediately, no other code changes needed.
DEPRECATED_SETTINGS: dict[str, str] = {}


def _parse_version(version: str) -> tuple[int, ...]:
    parts = []
    for piece in version.split("."):
        try:
            parts.append(int(piece))
        except ValueError:
            break
    return tuple(parts) if parts else (0,)


# ---------------------------------------------------------------------
# Version History (Part 17: VERSION HISTORY — "Display: Application
# Version, Database Version, Migration History, Plugin API Version,
# Export Format Version, Configuration Version.")
# ---------------------------------------------------------------------

def get_version_info(conn: sqlite3.Connection) -> dict:
    applied = migrator.get_applied_versions(conn)
    return {
        "application_version": DORWY_VERSION,
        "database_version": max(applied, default=0),
        "plugin_sdk_versions_supported": list(SUPPORTED_SDK_VERSIONS),
        "export_format_version": PACKAGE_FORMAT_VERSION,
        "configuration_version": settings_service.get_setting(conn, "configuration_version"),
        "migration_count": len(applied),
    }


def list_migration_history(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT version, description, applied_at FROM schema_migrations ORDER BY version"
    ).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------
# Migration Preview (Part 17: MIGRATION PREVIEW — "What will change,
# what will remain unchanged, estimated duration, possible risks,
# whether a backup is recommended.")
# ---------------------------------------------------------------------

def preview_migration(conn: sqlite3.Connection) -> dict:
    applied = migrator.get_applied_versions(conn)
    all_migrations = migrator.discover_migrations()
    pending = [
        {"version": version, "description": description}
        for version, description, _path in all_migrations
        if version not in applied
    ]
    return {
        "current_version": max(applied, default=0),
        "latest_available_version": max((v for v, _, _ in all_migrations), default=0),
        "up_to_date": len(pending) == 0,
        "pending_migrations": pending,
        # Every migration in this codebase is schema-only (CREATE TABLE
        # IF NOT EXISTS / ADD COLUMN, never a data rewrite over existing
        # rows) — an honest general statement instead of a fabricated
        # per-library duration estimate no model here could actually
        # back up.
        "estimated_duration": "Under a second, regardless of library size — every migration here only changes schema, never rewrites existing rows.",
        "backup_recommended": len(pending) > 0,
    }


# ---------------------------------------------------------------------
# Automatic Backup + Migration Report (Part 17: AUTOMATIC BACKUP,
# MIGRATION REPORT)
# ---------------------------------------------------------------------

def run_migration_with_backup(
    conn: sqlite3.Connection, db_path: str | Path, backups_dir: str | Path, create_backup_first: bool = True,
) -> dict:
    """The explicit, user-facing migration flow — distinct from
    `db/connection.py::ensure_library`, which applies pending
    migrations silently on every normal startup (every real desktop
    app does this; requiring manual confirmation just to open the app
    would be its own bad UX). This is for someone who wants to see
    what's about to happen, get a safety backup first, and read a real
    report afterward.
    """
    version_from = max(migrator.get_applied_versions(conn), default=0)
    backup_path = None
    warnings: list[str] = []

    if create_backup_first:
        backup_result = resources_service.create_backup(db_path, backups_dir)
        backup_path = backup_result.get("backup_path")

    start = time.perf_counter()
    applied = migrator.apply_pending_migrations(conn)
    duration_ms = round((time.perf_counter() - start) * 1000, 2)

    integrity = resources_service.run_integrity_check(conn)
    errors = [] if integrity["ok"] else integrity["messages"]
    if not integrity["ok"]:
        warnings.append("Post-migration integrity check reported issues — see 'errors'.")

    version_to = max(migrator.get_applied_versions(conn), default=0)
    report = {
        "version_from": version_from,
        "version_to": version_to,
        "actions_performed": applied,
        "warnings": warnings,
        "errors": errors,
        "recommendations": [] if not errors else ["Restore from the backup created before this migration."],
        "duration_ms": duration_ms,
        "backup_path": backup_path,
    }

    logs_service.log(
        conn, "error" if errors else "info", "migration",
        f"Migrated schema v{version_from} -> v{version_to} ({len(applied)} migration(s))." if applied
        else "Migration requested; database was already current.",
        context=report,
    )
    with conn:
        conn.execute(
            "INSERT INTO recovery_history (action_type, action_name, outcome, result_json) VALUES (?, ?, ?, ?)",
            ("migration", "run_migration_with_backup", "failure" if errors else "success", json.dumps(report, default=str)),
        )
    return report


def list_migration_reports(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    """Migration reports live in Part 16's `recovery_history` — one
    more `action_type`, not a table of their own (see this module's
    own docstring)."""
    rows = conn.execute(
        "SELECT * FROM recovery_history WHERE action_type = 'migration' ORDER BY created_at DESC, id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    results = []
    for row in rows:
        data = dict(row)
        data["result"] = json.loads(data.pop("result_json"))
        results.append(data)
    return results


# ---------------------------------------------------------------------
# Rollback (Part 17: ROLLBACK — "Where practical, support rollback. If
# rollback is impossible, explain why. Encourage restoring from backup
# when necessary.")
# ---------------------------------------------------------------------

def explain_rollback() -> dict:
    """Every migration here is additive (`CREATE TABLE IF NOT EXISTS`,
    never a `DROP`), which is exactly what makes forward migration safe
    to run silently on every startup — but it also means there's no
    generated "undo" script SQLite could run safely; reversing a schema
    change by hand risks losing whatever data a newer column or table
    was already holding. Restoring the pre-migration backup
    `run_migration_with_backup` makes is the actual safe rollback path
    (Part 17's own "encourage restoring from backup when necessary"),
    not a gap being papered over.
    """
    return {
        "rollback_supported": False,
        "reason": (
            "Migrations in this build are additive (new tables/columns only, never a destructive schema "
            "change), which is what makes them safe to run automatically — but there's no generated undo "
            "script that could reverse one without risking data a newer column or table might already hold."
        ),
        "recommended_action": "restore_backup",
    }


# ---------------------------------------------------------------------
# Plugin API Versioning (Part 17: PLUGIN API VERSIONING — "Plugins
# declare compatibility... Minimum Dorwy Version, Maximum Supported
# Version... Warn users before enabling incompatible plugins.")
# ---------------------------------------------------------------------

def check_plugin_compatibility(manifest: dict) -> list[str]:
    """Warnings, not hard failures — Part 17 says "warn," not "block."
    `min_dorwy_version`/`max_dorwy_version` are optional manifest keys
    this build recognizes but `plugins.manifest.validate_manifest`
    never requires; a plugin that omits them is simply not checked
    here, same as any manifest field this build doesn't understand
    (Part 17: LEGACY SUPPORT — "gracefully handle unknown fields").
    """
    warnings = []
    current = _parse_version(DORWY_VERSION)

    minimum = manifest.get("min_dorwy_version")
    if minimum and current < _parse_version(minimum):
        warnings.append(f"This plugin requires Dorwy {minimum} or newer (running {DORWY_VERSION}).")

    maximum = manifest.get("max_dorwy_version")
    if maximum and current > _parse_version(maximum):
        warnings.append(f"This plugin supports up to Dorwy {maximum} (running {DORWY_VERSION}).")

    return warnings


# ---------------------------------------------------------------------
# Legacy Support / Deprecation Policy
# ---------------------------------------------------------------------

def list_deprecated_settings_in_use(conn: sqlite3.Connection) -> list[dict]:
    current = settings_service.all_settings(conn)
    return [
        {"key": key, "reason": reason}
        for key, reason in DEPRECATED_SETTINGS.items()
        if key in current
    ]


# ---------------------------------------------------------------------
# Future Media Types (Part 17: FUTURE MEDIA TYPES — "The architecture
# should support new media categories without redesigning existing
# systems.")
# ---------------------------------------------------------------------

def list_known_media_types(conn: sqlite3.Connection) -> list[str]:
    """`media.media_type` has never been a fixed enum at the database
    level (see `db/migrations/0001_initial.sql`) — every system that
    touches a media item does so through `media_id`, generically. This
    just reports what's actually in use today; a brand new media_type
    value showing up here tomorrow needs no migration to work."""
    rows = conn.execute("SELECT DISTINCT media_type FROM media ORDER BY media_type").fetchall()
    return [row["media_type"] for row in rows]
