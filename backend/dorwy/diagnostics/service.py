"""Testing, Diagnostics, Safe Mode & Recovery (Part 16).

Safe Mode itself lives in `settings/service.py` (a plain flag, checked
directly by the systems it quiets — see that module's own docstring).
This module is everything else Part 16 asks for: the Diagnostics
Center's checks, non-destructive benchmarks, Simulation Mode, the
Diagnostic Snapshot, and the Recovery Center's own tool catalog —
composed almost entirely from functions that already exist elsewhere
in the codebase (`resources.py`, `search/service.py`,
`identity/service.py`, `health/service.py`, `automation/service.py`,
`portability/service.py`) rather than duplicating them. Every check
here is real: it reads the actual database, the actual `themes/*.json`
files, the actual installed plugins — nothing is a canned or simulated
result.

**Every check runs read-only.** "Benchmarks should never modify user
data" (Part 16) is true of every function below, diagnostics and
benchmarks alike — the one exception is `run_diagnostics` itself
writing one row to `recovery_history` to record that a diagnostic run
happened, which is the whole point of that table (Part 16: "Users
should always know what actions were performed").
"""

from __future__ import annotations

import json
import platform
import sqlite3
import time
from pathlib import Path

from dorwy.automation import service as automation_service
from dorwy.command_palette import service as command_palette_service
from dorwy.health import service as health_service
from dorwy.identity import service as identity_service
from dorwy.jobs import resources as resources_service
from dorwy.jobs import service as jobs_service
from dorwy.logs import service as logs_service
from dorwy.metadata.filename_parser import parse_filename
from dorwy.plugins import manifest as plugin_manifest
from dorwy.plugins import service as plugins_service
from dorwy.workspaces import service as workspaces_service
from dorwy.portability import service as portability_service
from dorwy.search import service as search_service
from dorwy.settings import service as settings_service
from dorwy.version import DORWY_VERSION

THEMES_DIR = Path(__file__).resolve().parents[3] / "themes"

# Part 16: THEME VALIDATION — "Inspect: Colors, Fonts, Icons, Assets,
# Variables, Layouts." What's actually checkable against
# `themes/*.json`'s real schema (see `tokens.css`'s own consumption of
# it) — "Icons"/"Assets"/"Layouts" aren't part of that file format in
# this build, so they're not pretend-checked here.
REQUIRED_THEME_KEYS = ("id", "name", "colors", "fonts")
REQUIRED_THEME_COLOR_KEYS = (
    "accent", "bg", "bgSidebar", "textPrimary", "textSecondary", "border", "success", "warning", "danger",
)

STATUSES = ("pass", "warning", "fail", "not_applicable")


def _result(name: str, status: str, message: str, **extra) -> dict:
    if status not in STATUSES:
        raise ValueError(f"Unknown diagnostic status: {status!r}. Expected one of {STATUSES}")
    return {"name": name, "status": status, "message": message, **extra}


# ---------------------------------------------------------------------
# Database Validation (Part 16: DATABASE VALIDATION — "Validate:
# Schema, Relationships, Indexes, UUID Integrity, Foreign Keys,
# Consistency.")
# ---------------------------------------------------------------------

def validate_database(conn: sqlite3.Connection) -> dict:
    integrity = resources_service.run_integrity_check(conn)
    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()

    # UUID Integrity: every object_uuids row should still point at a
    # real row. An orphan means the underlying entity was deleted
    # without `object_uuids` being cleaned up alongside it — genuinely
    # worth flagging, since a dangling UUID is exactly the kind of
    # thing a future import/backlink could resolve to nothing.
    uuid_rows = conn.execute("SELECT entity_type, entity_id, uuid FROM object_uuids").fetchall()
    orphaned_uuids = [
        dict(row) for row in uuid_rows if not identity_service.entity_exists(conn, row["entity_type"], row["entity_id"])
    ]

    results = [
        _result(
            "Schema integrity", "pass" if integrity["ok"] else "fail",
            "SQLite's own integrity check passed." if integrity["ok"] else "; ".join(integrity["messages"]),
        ),
        _result(
            "Foreign keys", "pass" if not fk_violations else "fail",
            "No foreign key violations." if not fk_violations
            else f"{len(fk_violations)} foreign key violation(s) found.",
            violations=[dict(row) for row in fk_violations],
        ),
        _result(
            "UUID integrity", "pass" if not orphaned_uuids else "warning",
            "Every UUID points at a real object." if not orphaned_uuids
            else f"{len(orphaned_uuids)} UUID(s) point at objects that no longer exist.",
            orphaned=orphaned_uuids,
        ),
    ]
    return {"checks": results, "healthy": all(r["status"] == "pass" for r in results)}


# ---------------------------------------------------------------------
# Search Validation (Part 16: SEARCH VALIDATION — "Verify: Search
# Index, Missing Entries, Duplicate Entries, Broken References.")
# ---------------------------------------------------------------------

def validate_search_index(conn: sqlite3.Connection) -> dict:
    media_count = conn.execute("SELECT COUNT(*) AS n FROM media").fetchone()["n"]
    indexed_titles = conn.execute(
        "SELECT media_id, COUNT(*) AS n FROM search_index WHERE source_type = 'title' GROUP BY media_id"
    ).fetchall()
    indexed_by_media = {row["media_id"]: row["n"] for row in indexed_titles}

    all_media_ids = {row["id"] for row in conn.execute("SELECT id FROM media").fetchall()}
    missing = sorted(all_media_ids - set(indexed_by_media))
    duplicated = sorted(media_id for media_id, count in indexed_by_media.items() if count > 1)

    orphaned_rows = conn.execute(
        """
        SELECT DISTINCT search_index.media_id FROM search_index
        LEFT JOIN media ON media.id = search_index.media_id
        WHERE media.id IS NULL
        """
    ).fetchall()
    orphaned = sorted(row["media_id"] for row in orphaned_rows)

    results = [
        _result(
            "Missing entries", "pass" if not missing else "warning",
            "Every media item has a search entry." if not missing
            else f"{len(missing)} media item(s) have no search entry.",
            media_ids=missing,
        ),
        _result(
            "Duplicate entries", "pass" if not duplicated else "warning",
            "No duplicate title entries." if not duplicated
            else f"{len(duplicated)} media item(s) have duplicate title entries.",
            media_ids=duplicated,
        ),
        _result(
            "Broken references", "pass" if not orphaned else "warning",
            "No search entries point at deleted media." if not orphaned
            else f"{len(orphaned)} search entries point at deleted media.",
            media_ids=orphaned,
        ),
    ]
    return {
        "checks": results,
        "media_count": media_count,
        "indexed_count": len(indexed_by_media),
        "healthy": all(r["status"] == "pass" for r in results),
    }


# ---------------------------------------------------------------------
# Plugin Validation (Part 16: PLUGIN VALIDATION — "Check:
# Compatibility, Permissions, Version, Capabilities, Dependencies,
# Broken Extensions.")
# ---------------------------------------------------------------------

def validate_plugins(conn: sqlite3.Connection) -> dict:
    results = []
    for plugin in plugins_service.list_plugins(conn):
        issues = []
        manifest = json.loads(
            conn.execute("SELECT manifest_json FROM plugins WHERE id = ?", (plugin["id"],)).fetchone()["manifest_json"]
        )
        manifest_errors = plugin_manifest.validate_manifest(manifest)
        if manifest_errors:
            issues.extend(manifest_errors)
        if plugin["sdk_version"] not in plugin_manifest.SUPPORTED_SDK_VERSIONS:
            issues.append(
                f"sdk_version {plugin['sdk_version']!r} is not supported "
                f"(supported: {sorted(plugin_manifest.SUPPORTED_SDK_VERSIONS)})."
            )
        missing_permissions = set(plugin["permissions_requested"]) - set(plugin["permissions_granted"])
        if plugin["state"] == "enabled" and missing_permissions:
            issues.append(f"Enabled but missing granted permission(s): {sorted(missing_permissions)}.")
        for dependency_id in manifest.get("depends_on", []):
            dependency = plugins_service.get_plugin(conn, dependency_id)
            if dependency is None:
                issues.append(f"Depends on {dependency_id!r}, which is not installed.")
            elif dependency["state"] != "enabled":
                issues.append(f"Depends on {dependency_id!r}, which is installed but not enabled.")

        results.append(
            _result(
                plugin["name"], "pass" if not issues else "fail",
                "No issues found." if not issues else "; ".join(issues),
                plugin_id=plugin["id"], issues=issues,
            )
        )
    return {"checks": results, "healthy": all(r["status"] == "pass" for r in results)}


# ---------------------------------------------------------------------
# Theme Validation (Part 16: THEME VALIDATION)
# ---------------------------------------------------------------------

def validate_themes(themes_dir: str | Path | None = None) -> dict:
    themes_dir = Path(themes_dir) if themes_dir is not None else THEMES_DIR
    results = []
    theme_files = sorted(themes_dir.glob("*.json")) if themes_dir.is_dir() else []
    for path in theme_files:
        issues = []
        try:
            theme = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            results.append(_result(path.name, "fail", f"Could not read/parse: {exc}"))
            continue
        for key in REQUIRED_THEME_KEYS:
            if key not in theme:
                issues.append(f"Missing required key: {key!r}")
        colors = theme.get("colors", {})
        for key in REQUIRED_THEME_COLOR_KEYS:
            if key not in colors:
                issues.append(f"Missing required color: {key!r}")
        results.append(
            _result(
                theme.get("name", path.name), "pass" if not issues else "fail",
                "No issues found." if not issues else "; ".join(issues), file=path.name,
            )
        )
    if not theme_files:
        results.append(_result("Themes", "warning", f"No theme files found under {themes_dir}."))
    return {"checks": results, "healthy": all(r["status"] in ("pass",) for r in results if r["status"] != "warning")}


# ---------------------------------------------------------------------
# Workspace Validation (Part 16: WORKSPACE VALIDATION)
# ---------------------------------------------------------------------

_VALID_THUMBNAIL_SIZES = {"small", "medium", "large"}
_VALID_SIDEBAR_STATES = {"true", "false"}


def validate_workspaces(conn: sqlite3.Connection) -> dict:
    """A `workspaces` table exists as of migration 0012 — this now runs
    a real check instead of returning the `not_applicable` placeholder
    it used to (see docs/ARCHITECTURE.md's now-corrected Part 10/16
    scope notes). Each saved layout is checked against the same value
    sets the settings layer itself accepts, since a workspace is just a
    named snapshot of `sidebar_collapsed`/`thumbnail_size` — there's no
    way for one to reference something that "no longer exists" the way
    an automation rule's collection_id can, so drift in stored values
    is the only real failure mode here."""
    workspaces = workspaces_service.list_workspaces(conn)
    if not workspaces:
        return {
            "checks": [
                _result(
                    "Workspaces", "pass",
                    "No saved workspace layouts yet — nothing to validate.",
                )
            ],
            "healthy": True,
        }

    results = []
    for workspace in workspaces:
        issues = []
        if workspace["sidebar_collapsed"] not in _VALID_SIDEBAR_STATES:
            issues.append(f"Invalid sidebar_collapsed value: {workspace['sidebar_collapsed']!r}")
        if workspace["thumbnail_size"] not in _VALID_THUMBNAIL_SIZES:
            issues.append(f"Invalid thumbnail_size value: {workspace['thumbnail_size']!r}")
        results.append(
            _result(
                workspace["name"], "pass" if not issues else "fail",
                "No issues found." if not issues else "; ".join(issues),
                workspace_id=workspace["id"], issues=issues,
            )
        )
    return {"checks": results, "healthy": all(r["status"] == "pass" for r in results)}


# ---------------------------------------------------------------------
# Automation Validation (Part 16: implied by "Automation Validation" —
# every rule's structure is already enforced at write time by
# `automation.create_rule`/`update_rule`; what's worth checking *after
# the fact* is vocabulary drift and dangling references a later version
# could introduce.)
# ---------------------------------------------------------------------

def validate_automation(conn: sqlite3.Connection) -> dict:
    results = []
    for rule in automation_service.list_rules(conn):
        issues = []
        if rule["trigger"] not in automation_service.TRIGGERS:
            issues.append(f"Unknown trigger: {rule['trigger']!r}")
        for action in rule["actions"]:
            action_type = action.get("type")
            if action_type not in automation_service.ACTION_TYPES:
                issues.append(f"Unknown action type: {action_type!r}")
                continue
            if action_type in ("add_collection", "remove_collection"):
                collection_id = action.get("collection_id")
                exists = conn.execute("SELECT 1 FROM collections WHERE id = ?", (collection_id,)).fetchone()
                if not exists:
                    issues.append(f"References collection_id {collection_id}, which no longer exists.")
        results.append(
            _result(
                rule["name"], "pass" if not issues else "fail",
                "No issues found." if not issues else "; ".join(issues), rule_id=rule["id"], issues=issues,
            )
        )
    return {"checks": results, "healthy": all(r["status"] == "pass" for r in results)}


# ---------------------------------------------------------------------
# Health Validation — thin wrapper; Part 14 already does the real work.
# ---------------------------------------------------------------------

def validate_health(
    conn: sqlite3.Connection, db_path: str | Path, assets_dir: str | Path, cache_dir: str | Path,
    backups_dir: str | Path,
) -> dict:
    score = health_service.get_health_score(conn, db_path, assets_dir, cache_dir, backups_dir)
    status = "pass" if score["critical_count"] == 0 and score["warning_count"] == 0 else (
        "fail" if score["critical_count"] > 0 else "warning"
    )
    return {
        "checks": [_result("Health Center", status, f"{score['score_label']} ({score['score_value']}/100).", **score)],
        "healthy": status == "pass",
    }


# ---------------------------------------------------------------------
# Simulation Mode (Part 16: SIMULATION MODE — "Import Simulation,
# Export Simulation, Automation Dry Run, Migration Preview, Repair
# Preview. Users should understand outcomes before execution.")
# ---------------------------------------------------------------------

def simulate_export(
    conn: sqlite3.Connection, assets_dir: str | Path, media_ids: list[int] | None = None,
) -> dict:
    """Building the package without writing it anywhere is already a
    full, honest simulation — `build_export_package` never touches
    disk on its own (only `export_package_to_file` does)."""
    package = portability_service.build_export_package(conn, media_ids=media_ids, assets_dir=assets_dir)
    return {
        "would_export_media": len(package["media"]),
        "would_export_collections": len(package["collections"]),
        "would_export_automation_rules": len(package["automation_rules"]),
    }


def simulate_import(conn: sqlite3.Connection, package_path: str | Path, mode: str = "merge") -> dict:
    """Part 15's `preview_import` already *is* a dry run — reused
    directly rather than re-implemented."""
    return portability_service.preview_import(conn, package_path, mode=mode)


def simulate_automation_rule(conn: sqlite3.Connection, rule_id: int, media_id: int) -> dict:
    """Part 9's `test_rule` already *is* a dry run — same reuse."""
    return automation_service.test_rule(conn, rule_id, media_id)


def preview_repair_broken_references(conn: sqlite3.Connection) -> dict:
    """The one recovery tool whose real function already separates
    "find" from "fix" (`validate_references` vs. `repair_broken_references`)
    — this is just naming that existing split for the Diagnostics
    Center's own Simulation Mode."""
    return identity_service.validate_references(conn)


# ---------------------------------------------------------------------
# Aggregate diagnostics run
# ---------------------------------------------------------------------

CHECK_NAMES = (
    "database", "search", "plugins", "themes", "workspaces", "automation", "health",
)


def run_diagnostics(
    conn: sqlite3.Connection, db_path: str | Path, assets_dir: str | Path, cache_dir: str | Path,
    backups_dir: str | Path, checks: list[str] | None = None,
) -> dict:
    """Runs every check in `CHECK_NAMES`, or just the ones named in
    `checks`. Records one `recovery_history` row either way (Part 16:
    "Maintain history of: ... Diagnostics"). Never modifies user
    data — every function this calls is itself read-only."""
    selected = checks if checks is not None else list(CHECK_NAMES)
    unknown = set(selected) - set(CHECK_NAMES)
    if unknown:
        raise ValueError(f"Unknown diagnostic check(s): {sorted(unknown)}. Expected one of {CHECK_NAMES}")

    results = {}
    if "database" in selected:
        results["database"] = validate_database(conn)
    if "search" in selected:
        results["search"] = validate_search_index(conn)
    if "plugins" in selected:
        results["plugins"] = validate_plugins(conn)
    if "themes" in selected:
        results["themes"] = validate_themes()
    if "workspaces" in selected:
        results["workspaces"] = validate_workspaces(conn)
    if "automation" in selected:
        results["automation"] = validate_automation(conn)
    if "health" in selected:
        results["health"] = validate_health(conn, db_path, assets_dir, cache_dir, backups_dir)

    report = {
        "checks_run": selected,
        "results": results,
        "healthy": all(section["healthy"] for section in results.values()),
    }
    _record_recovery_history(conn, "diagnostic", "run_diagnostics", report)
    return report


# ---------------------------------------------------------------------
# Benchmarks (Part 16: BENCHMARKS — "Users may benchmark: Search Speed,
# Database Performance, Thumbnail Generation, Metadata Processing,
# Import Speed, Export Speed, Automation Performance, Background Jobs.
# Benchmarks should never modify user data.")
# ---------------------------------------------------------------------

def _timed(fn) -> tuple[float, object]:
    start = time.perf_counter()
    result = fn()
    return (time.perf_counter() - start) * 1000, result


def benchmark_search(conn: sqlite3.Connection, query: str = "the", iterations: int = 20) -> dict:
    durations = []
    for _ in range(iterations):
        elapsed_ms, _ = _timed(lambda: search_service.search(conn, query, limit=25))
        durations.append(elapsed_ms)
    return _summarize_durations("Search", iterations, durations)


def benchmark_database(conn: sqlite3.Connection, iterations: int = 20) -> dict:
    """A representative read (list every media item) rather than a
    write — writing throwaway rows during a benchmark is exactly the
    kind of user-data side effect Part 16 rules out."""
    durations = []
    for _ in range(iterations):
        elapsed_ms, _ = _timed(lambda: conn.execute("SELECT * FROM media ORDER BY sort_title LIMIT 200").fetchall())
        durations.append(elapsed_ms)
    return _summarize_durations("Database read", iterations, durations)


def benchmark_thumbnail(cache_dir: str | Path, iterations: int = 5) -> dict:
    """Generates a small synthetic image in a temp directory rather
    than touching any real media file or the real thumbnail cache —
    `force=True` on a throwaway source so every iteration does real
    work instead of hitting the cache after the first call."""
    try:
        from PIL import Image
    except ImportError:
        return {"name": "Thumbnail generation", "skipped": True, "reason": "Pillow is not installed."}

    import tempfile

    from dorwy.artwork.service import generate_thumbnail

    durations = []
    with tempfile.TemporaryDirectory() as tmp_dir, tempfile.TemporaryDirectory() as bench_cache_dir:
        source_path = Path(tmp_dir) / "benchmark_source.png"
        Image.new("RGB", (1200, 1800), color=(80, 100, 160)).save(source_path)
        for _ in range(iterations):
            elapsed_ms, _ = _timed(
                lambda: generate_thumbnail(bench_cache_dir, source_path, max_size=320, force=True)
            )
            durations.append(elapsed_ms)
    return _summarize_durations("Thumbnail generation", iterations, durations)


def benchmark_metadata(iterations: int = 200) -> dict:
    """Filename parsing needs no database or filesystem at all —
    exactly the kind of pure-function throughput Part 16's "Metadata
    Processing" benchmark is asking about."""
    sample_filenames = [
        "The.Matrix.1999.1080p.mkv", "Cowboy.Bebop.S01E05.mkv", "Spirited.Away.2001.mkv",
        "Breaking.Bad.S03E07.WEB.mkv", "Interstellar.2014.2160p.mkv",
    ]
    durations = []
    for i in range(iterations):
        filename = sample_filenames[i % len(sample_filenames)]
        elapsed_ms, _ = _timed(lambda: parse_filename(filename))
        durations.append(elapsed_ms)
    return _summarize_durations("Metadata filename parsing", iterations, durations)


def _summarize_durations(name: str, iterations: int, durations_ms: list[float]) -> dict:
    return {
        "name": name,
        "iterations": iterations,
        "total_ms": round(sum(durations_ms), 3),
        "avg_ms": round(sum(durations_ms) / len(durations_ms), 3) if durations_ms else 0,
        "min_ms": round(min(durations_ms), 3) if durations_ms else 0,
        "max_ms": round(max(durations_ms), 3) if durations_ms else 0,
    }


def run_benchmarks(
    conn: sqlite3.Connection, cache_dir: str | Path, include: list[str] | None = None,
) -> dict:
    available = ("search", "database", "thumbnail", "metadata")
    selected = include if include is not None else list(available)
    unknown = set(selected) - set(available)
    if unknown:
        raise ValueError(f"Unknown benchmark(s): {sorted(unknown)}. Expected one of {available}")

    results = {}
    if "search" in selected:
        results["search"] = benchmark_search(conn)
    if "database" in selected:
        results["database"] = benchmark_database(conn)
    if "thumbnail" in selected:
        results["thumbnail"] = benchmark_thumbnail(cache_dir)
    if "metadata" in selected:
        results["metadata"] = benchmark_metadata()

    report = {"results": results}
    _record_recovery_history(conn, "benchmark", "run_benchmarks", report)
    return report


# ---------------------------------------------------------------------
# Diagnostic Snapshot (Part 16: DIAGNOSTIC SNAPSHOT)
# ---------------------------------------------------------------------

def generate_diagnostic_snapshot(
    conn: sqlite3.Connection, db_path: str | Path, assets_dir: str | Path, cache_dir: str | Path,
    backups_dir: str | Path,
) -> dict:
    """"Exclude personal content by default" — every field here is a
    count, a version, or a status, never a title, a note's text, or
    anything else the user actually wrote."""
    from dorwy.db.migrator import discover_migrations, get_applied_versions

    applied = get_applied_versions(conn)
    latest_available = max((v for v, _, _ in discover_migrations()), default=0)

    plugins = plugins_service.list_plugins(conn)
    resource_usage = resources_service.get_resource_usage(conn, db_path, cache_dir, assets_dir)
    jobs_summary = {
        status: len(jobs_service.list_jobs(conn, status=status, limit=1000))
        for status in ("pending", "running", "failed")
    }
    recent_errors = logs_service.list_logs(conn, level="error", limit=20)
    health_summary = health_service.get_health_score(conn, db_path, assets_dir, cache_dir, backups_dir)
    search_index_entries = conn.execute("SELECT COUNT(*) AS n FROM search_index").fetchone()["n"]

    return {
        "application_version": DORWY_VERSION,
        "database_version": max(applied, default=0),
        "database_version_current": max(applied, default=0) >= latest_available,
        "operating_system": {"system": platform.system(), "release": platform.release(), "machine": platform.machine()},
        "installed_plugins": len(plugins),
        "enabled_plugins": len([p for p in plugins if p["state"] == "enabled"]),
        "theme": settings_service.get_setting(conn, "theme"),
        # Part 16: no "currently active workspace" is tracked as its own
        # concept (switch_workspace only applies settings, it doesn't
        # flag a row as active) — the most recently switched-to one,
        # from the same recent_items trail "Recent Workspaces" reads,
        # is the honest answer to "which workspace is this," not a
        # fabricated always-on pointer.
        "workspace": (
            recent_workspaces[0]["item_label"]
            if (recent_workspaces := command_palette_service.list_recent_items(conn, "workspace", limit=1))
            else None
        ),
        "safe_mode_active": settings_service.is_safe_mode_active(conn),
        "resource_usage": resource_usage,
        "job_queue": jobs_summary,
        "recent_error_count": len(recent_errors),
        "recent_errors": [
            {"component": e["component"], "message": e["message"], "created_at": e["created_at"]}
            for e in recent_errors
        ],
        "health_summary": {
            "score_label": health_summary["score_label"],
            "score_value": health_summary["score_value"],
            "issue_count": health_summary["issue_count"],
        },
        "search_index_entries": search_index_entries,
        "configuration_summary": {
            k: v for k, v in settings_service.all_settings(conn).items() if k != "preferred_external_player"
        },
    }


def export_diagnostic_snapshot(snapshot: dict, format: str = "json") -> str:
    if format == "json":
        return json.dumps(snapshot, indent=2, default=str)
    if format == "markdown":
        lines = ["# Dorwy Diagnostic Snapshot", ""]
        for key, value in snapshot.items():
            lines.append(f"- **{key}**: {value if not isinstance(value, (dict, list)) else json.dumps(value)}")
        return "\n".join(lines)
    raise ValueError(f"Unknown export format: {format!r}. Expected one of ['json', 'markdown']")


# ---------------------------------------------------------------------
# Recovery Center (Part 16: RECOVERY TOOLS, RECOVERY HISTORY)
# ---------------------------------------------------------------------

def _record_recovery_history(conn: sqlite3.Connection, action_type: str, action_name: str, result: dict) -> None:
    outcome = "success"
    if isinstance(result.get("healthy"), bool) and not result["healthy"]:
        outcome = "failure"
    with conn:
        conn.execute(
            "INSERT INTO recovery_history (action_type, action_name, outcome, result_json) VALUES (?, ?, ?, ?)",
            (action_type, action_name, outcome, json.dumps(result, default=str)[:100_000]),
        )


def list_recovery_history(conn: sqlite3.Connection, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM recovery_history ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
    ).fetchall()
    results = []
    for row in rows:
        data = dict(row)
        data["result"] = json.loads(data.pop("result_json"))
        results.append(data)
    return results


def run_repair(conn: sqlite3.Connection, repair_name: str, **kwargs) -> dict:
    """The Recovery Center's own dispatch table — every entry is a
    direct call to an existing, already-tested function (never through
    the job queue, so these keep working while Safe Mode is active;
    see `settings.is_safe_mode_active`'s docstring), with the result
    always recorded to `recovery_history`.
    """
    repairs = {
        "repair_broken_references": lambda: identity_service.repair_broken_references(conn),
        "rebuild_search_index": lambda: search_service.rebuild_search_index(conn),
        "optimize_database": lambda: resources_service.optimize_database(conn),
        "vacuum_database": lambda: resources_service.vacuum_database(conn),
        "clear_cache": lambda: resources_service.clear_cache(kwargs["cache_dir"], kwargs.get("subfolder")),
        "reset_configuration": lambda: settings_service.reset_configuration(conn),
        "reset_theme": lambda: settings_service.reset_theme(conn),
        "disable_all_plugins": lambda: _disable_all_plugins(conn),
    }
    if repair_name not in repairs:
        raise ValueError(f"Unknown repair: {repair_name!r}. Expected one of {sorted(repairs)}")

    result = repairs[repair_name]()
    _record_recovery_history(conn, "repair", repair_name, {"healthy": True, "result": result})
    return result


def _disable_all_plugins(conn: sqlite3.Connection) -> dict:
    """Part 16: RECOVERY TOOLS — "Disable Plugin[s]," and Safe Mode's
    own "Disable: Plugins" made concrete as a one-click bulk action
    rather than one plugin at a time."""
    disabled = []
    for plugin in plugins_service.list_plugins(conn, state="enabled"):
        plugins_service.disable_plugin(conn, plugin["id"], reason="Disabled via Recovery Center.")
        disabled.append(plugin["id"])
    return {"disabled_plugin_ids": disabled}
