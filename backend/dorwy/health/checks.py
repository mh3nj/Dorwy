"""Individual Health Center checks (Part 14: HEALTH CHECKS).

Every function here takes a connection and returns one issue dict:

    {"check": "missing_media_files", "severity": "warning", "count": 3,
     "summary": "3 media files can't be found on disk",
     "repair_action": "verify_media_files", "sample_ids": [12, 47, 88]}

`count == 0` always means a clean bill of health for that check —
`health/service.py` filters those out of the "problems" view but keeps
every check in the full report, so a clean result is still visible
proof the check ran, not just an absence of complaints.

`repair_action`, where set, names an existing command elsewhere in
this codebase that addresses the issue — the Health Center's job is
to *surface* problems clearly, not maintain a second copy of every
repair. Where no single existing command fixes something (most of the
"duplicate X" and "orphaned Y" checks), it's `None` and the summary
says what a person should do about it instead.

Severity is assigned by what's actually at stake: `critical` for
things that mean data quietly isn't doing what the user thinks it's
doing (broken references, invalid ratings), `warning` for things that
are inconvenient but harmless (missing thumbnails, an overdue backup),
`info` for things that are just worth knowing (duplicate candidates,
unused automation rules).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def _issue(check: str, severity: str, count: int, summary: str, repair_action: str | None = None, sample_ids=None) -> dict:
    return {
        "check": check,
        "severity": severity if count else "ok",
        "count": count,
        "summary": summary,
        "repair_action": repair_action if count else None,
        "sample_ids": (sample_ids or [])[:10],
    }


# ---------------------------------------------------------------------
# Files & artwork
# ---------------------------------------------------------------------

def check_missing_media_files(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "SELECT media_id FROM media_files WHERE missing_since IS NOT NULL"
    ).fetchall()
    return _issue(
        "missing_media_files", "warning", len(rows),
        f"{len(rows)} media file(s) can't be found on disk" if rows else "All referenced media files are present",
        repair_action="verify_media_files" if rows else None,
        sample_ids=[row["media_id"] for row in rows],
    )


def check_broken_artwork(conn: sqlite3.Connection, assets_dir: str | Path) -> dict:
    assets_dir = Path(assets_dir)
    rows = conn.execute(
        "SELECT id, poster_path FROM media WHERE poster_path IS NOT NULL "
        "UNION SELECT id, backdrop_path FROM media WHERE backdrop_path IS NOT NULL"
    ).fetchall()
    broken = [row["id"] for row in rows if not (assets_dir / row["poster_path"]).exists()]
    return _issue(
        "broken_artwork_references", "warning", len(broken),
        f"{len(broken)} artwork reference(s) point at missing files" if broken else "All artwork references resolve",
        sample_ids=broken,
    )


def check_missing_gallery_images(conn: sqlite3.Connection, assets_dir: str | Path) -> dict:
    assets_dir = Path(assets_dir)
    rows = conn.execute("SELECT id, media_id, path FROM gallery_images").fetchall()
    broken = [row["media_id"] for row in rows if not (assets_dir / row["path"]).exists()]
    return _issue(
        "missing_gallery_images", "warning", len(broken),
        f"{len(broken)} gallery image(s) can't be found" if broken else "All gallery images are present",
        sample_ids=broken,
    )


def check_missing_attachments(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT id, media_id, path FROM attachments").fetchall()
    broken = [row["media_id"] for row in rows if not Path(row["path"]).exists()]
    return _issue(
        "missing_attachments", "warning", len(broken),
        f"{len(broken)} attachment(s) can't be found on disk" if broken else "All attachments are present",
        sample_ids=broken,
    )


def check_missing_thumbnails(conn: sqlite3.Connection, cache_dir: str | Path) -> dict:
    """Not a defect by itself — thumbnails regenerate on demand (Part
    6) — so this is `info`, not `warning`: purely "you might notice a
    moment of loading" rather than anything broken."""
    cache_dir = Path(cache_dir)
    posters = conn.execute(
        "SELECT COUNT(*) AS n FROM media WHERE poster_path IS NOT NULL"
    ).fetchone()["n"]
    thumbnails_dir = cache_dir / "thumbnails"
    cached = len(list(thumbnails_dir.glob("*"))) if thumbnails_dir.exists() else 0
    missing = max(posters - cached, 0)
    return _issue(
        "missing_thumbnails", "info", missing,
        f"{missing} poster(s) don't have a cached thumbnail yet" if missing else "Thumbnail cache is up to date",
        repair_action="generate_thumbnails_batch" if missing else None,
    )


# ---------------------------------------------------------------------
# Links & references
# ---------------------------------------------------------------------

def check_broken_internal_links(conn: sqlite3.Connection) -> dict:
    from dorwy.identity.service import validate_references

    report = validate_references(conn)
    broken = report["broken"]
    return _issue(
        "broken_internal_links", "critical", len(broken),
        f"{len(broken)} internal link(s) (wiki-links, backlinks, relationships) point at something that no longer exists"
        if broken else "Every internal link resolves",
        repair_action="repair_broken_references" if broken else None,
    )


# ---------------------------------------------------------------------
# Duplicates
# ---------------------------------------------------------------------

def check_duplicate_media(conn: sqlite3.Connection) -> dict:
    from dorwy.metadata.duplicates import find_possible_duplicates

    groups = find_possible_duplicates(conn)
    total = sum(len(group["items"]) for group in groups)
    return _issue(
        "duplicate_media", "info", total,
        f"{len(groups)} possible duplicate group(s) found ({total} items)" if groups else "No likely duplicate media found",
    )


def _find_case_insensitive_duplicate_names(conn: sqlite3.Connection, table: str, name_column: str = "name") -> list[str]:
    rows = conn.execute(
        f"SELECT LOWER(TRIM({name_column})) AS key, COUNT(*) AS n FROM {table} "
        f"GROUP BY key HAVING n > 1"
    ).fetchall()
    return [row["key"] for row in rows]


def check_duplicate_tags(conn: sqlite3.Connection) -> dict:
    dupes = _find_case_insensitive_duplicate_names(conn, "tags")
    return _issue(
        "duplicate_tags", "info", len(dupes),
        f"{len(dupes)} tag name(s) exist more than once with different casing/spacing" if dupes else "No duplicate tags",
        repair_action="merge_tags" if dupes else None,
    )


def check_duplicate_collections(conn: sqlite3.Connection) -> dict:
    dupes = _find_case_insensitive_duplicate_names(conn, "collections")
    return _issue(
        "duplicate_collections", "info", len(dupes),
        f"{len(dupes)} collection name(s) look like duplicates" if dupes else "No duplicate collections",
        repair_action="merge_collections" if dupes else None,
    )


def check_duplicate_artists(conn: sqlite3.Connection) -> dict:
    dupes = _find_case_insensitive_duplicate_names(conn, "people")
    return _issue(
        "duplicate_artists", "info", len(dupes),
        f"{len(dupes)} person name(s) look like duplicates" if dupes else "No duplicate people",
        repair_action="merge_people" if dupes else None,
    )


def check_duplicate_albums(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "SELECT LOWER(TRIM(sort_title)) AS key, COUNT(*) AS n FROM media "
        "WHERE media_type = 'album' AND sort_title IS NOT NULL GROUP BY key HAVING n > 1"
    ).fetchall()
    return _issue(
        "duplicate_albums", "info", len(rows),
        f"{len(rows)} album title(s) appear more than once" if rows else "No duplicate album titles",
    )


def check_duplicate_notes(conn: sqlite3.Connection) -> dict:
    """Exact-text duplicates on the same media item — almost always an
    accidental double-submit, not two different thoughts that happen
    to read the same."""
    rows = conn.execute(
        "SELECT media_id, markdown_content, COUNT(*) AS n FROM notes "
        "GROUP BY media_id, markdown_content HAVING n > 1"
    ).fetchall()
    return _issue(
        "duplicate_notes", "info", len(rows),
        f"{len(rows)} note(s) appear to be accidental duplicates on the same item" if rows else "No duplicate notes found",
    )


# ---------------------------------------------------------------------
# Orphans (structurally prevented by ON DELETE CASCADE — these checks
# exist as defence in depth, e.g. for a database edited outside Dorwy)
# ---------------------------------------------------------------------

def check_orphaned_notes(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "SELECT notes.id FROM notes LEFT JOIN media ON media.id = notes.media_id WHERE media.id IS NULL"
    ).fetchall()
    return _issue(
        "orphaned_notes", "warning", len(rows),
        f"{len(rows)} note(s) reference a media item that no longer exists" if rows else "No orphaned notes",
        sample_ids=[row["id"] for row in rows],
    )


def check_orphaned_attachments(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "SELECT attachments.id FROM attachments LEFT JOIN media ON media.id = attachments.media_id WHERE media.id IS NULL"
    ).fetchall()
    return _issue(
        "orphaned_attachments", "warning", len(rows),
        f"{len(rows)} attachment(s) reference a media item that no longer exists" if rows else "No orphaned attachments",
        sample_ids=[row["id"] for row in rows],
    )


def check_orphaned_timeline_events(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "SELECT timeline_events.id FROM timeline_events LEFT JOIN media ON media.id = timeline_events.media_id "
        "WHERE media.id IS NULL"
    ).fetchall()
    return _issue(
        "orphaned_timeline_events", "warning", len(rows),
        f"{len(rows)} timeline event(s) reference a media item that no longer exists" if rows else "No orphaned timeline events",
        sample_ids=[row["id"] for row in rows],
    )


# ---------------------------------------------------------------------
# Data validity
# ---------------------------------------------------------------------

def check_invalid_ratings(conn: sqlite3.Connection) -> dict:
    fields = (
        "overall", "story", "characters", "music", "visuals", "animation", "voice_acting",
        "comedy", "pacing", "ending", "rewatch_value", "originality", "emotional_impact", "technical_quality",
    )
    clause = " OR ".join(f"({field} IS NOT NULL AND ({field} < 0 OR {field} > 10))" for field in fields)
    rows = conn.execute(f"SELECT id FROM ratings WHERE {clause}").fetchall()
    return _issue(
        "invalid_ratings", "critical", len(rows),
        f"{len(rows)} rating record(s) have a score outside the valid 0-10 range" if rows else "All rating values are valid",
        sample_ids=[row["id"] for row in rows],
    )


def check_invalid_bookmarks(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT id FROM bookmarks WHERE timestamp_seconds < 0").fetchall()
    return _issue(
        "invalid_bookmarks", "critical", len(rows),
        f"{len(rows)} bookmark(s) have a negative timestamp" if rows else "All bookmark timestamps are valid",
        sample_ids=[row["id"] for row in rows],
    )


def check_search_index_consistency(conn: sqlite3.Connection) -> dict:
    """Not "is it corrupt" (that's Database Integrity) but "is it
    complete": does every media item have a title entry in the index?
    Drift here means the FTS triggers didn't fire for some row —
    possible after a manual DB edit, not during normal use."""
    expected = conn.execute("SELECT COUNT(*) AS n FROM media").fetchone()["n"]
    actual = conn.execute(
        "SELECT COUNT(DISTINCT media_id) AS n FROM search_index WHERE source_type = 'title'"
    ).fetchone()["n"]
    missing = max(expected - actual, 0)
    return _issue(
        "search_index_consistency", "warning", missing,
        f"{missing} media item(s) are missing from the search index" if missing else "Search index matches the library",
        repair_action="rebuild_search_index" if missing else None,
    )


# ---------------------------------------------------------------------
# Automation, themes, settings
# ---------------------------------------------------------------------

def check_automation_rules(conn: sqlite3.Connection) -> dict:
    """Broken/invalid/unused rules in one pass — Part 14 lists these as
    separate checks, but they all come from the same scan over
    `automation_rules` and read better as one combined issue with a
    breakdown than five checks that are each almost always empty."""
    import json as jsonlib

    rows = conn.execute("SELECT * FROM automation_rules").fetchall()
    problems = []
    for row in rows:
        try:
            actions = jsonlib.loads(row["actions_json"])
            jsonlib.loads(row["conditions_json"])
        except (ValueError, TypeError):
            problems.append(row["id"])
            continue
        if not actions:
            problems.append(row["id"])  # a rule that can never do anything
            continue
        for action in actions:
            if action.get("type") == "add_collection":
                exists = conn.execute(
                    "SELECT 1 FROM collections WHERE id = ?", (action.get("collection_id"),)
                ).fetchone()
                if not exists:
                    problems.append(row["id"])
                    break

    return _issue(
        "automation_rule_validation", "warning", len(problems),
        f"{len(problems)} automation rule(s) reference something that no longer exists or can't run" if problems
        else "All automation rules are valid",
        sample_ids=problems,
    )


def check_theme_validation(conn: sqlite3.Connection) -> dict:
    import json as jsonlib

    rows = conn.execute("SELECT id, name, definition_json FROM themes").fetchall()
    invalid = []
    for row in rows:
        try:
            definition = jsonlib.loads(row["definition_json"])
        except (ValueError, TypeError):
            invalid.append(row["id"])
            continue
        if not isinstance(definition, dict) or "colors" not in definition:
            invalid.append(row["id"])
    return _issue(
        "theme_validation", "warning", len(invalid),
        f"{len(invalid)} theme(s) have an invalid or incomplete definition" if invalid else "All themes are valid",
        sample_ids=invalid,
    )


def check_settings_validation(conn: sqlite3.Connection) -> dict:
    """Rather than an allowlist of every key any module has ever
    defined (which would need updating every time a new settings key
    is added anywhere), this checks *type* validity from the naming
    convention this codebase already follows consistently: keys
    ending in `_enabled`/`_battery`/`_playing` are booleans stored as
    the literal strings `"true"`/`"false"`, and `_mb`/`_jobs` keys are
    numeric."""
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    invalid = []
    for row in rows:
        key, value = row["key"], row["value"]
        if key.endswith(("_enabled", "_battery", "_playing")) and value not in ("true", "false"):
            invalid.append(key)
        elif key.endswith(("_mb", "_jobs")) and not (value or "").lstrip("-").isdigit():
            invalid.append(key)
    return _issue(
        "settings_validation", "warning", len(invalid),
        f"{len(invalid)} stored setting(s) have a value that doesn't match their expected type" if invalid
        else "All settings have valid values",
        sample_ids=invalid,
    )


def check_workspace_validation(conn: sqlite3.Connection) -> dict:
    """No `workspaces` table exists in this build (same documented gap
    as Parts 10, 12, and 13) — always clean, trivially, because there's
    nothing yet to be invalid."""
    return _issue("workspace_validation", "info", 0, "No workspaces exist in this build yet")


def _is_writable(path: Path) -> bool:
    import os

    return os.access(path, os.W_OK)


def check_library_configuration(conn: sqlite3.Connection, db_path: str | Path) -> dict:
    db_path = Path(db_path)
    problems = []
    if not db_path.exists():
        problems.append("database file missing")
    elif not (db_path.parent.exists() and _is_writable(db_path.parent)):
        problems.append("library directory is not writable")
    return _issue(
        "library_configuration", "critical", len(problems),
        "; ".join(problems) if problems else "Library configuration is healthy",
    )


# ---------------------------------------------------------------------
# Snapshots
# ---------------------------------------------------------------------

def check_snapshot_consistency(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "SELECT snapshots.id FROM snapshots LEFT JOIN media ON media.id = snapshots.media_id WHERE media.id IS NULL"
    ).fetchall()
    return _issue(
        "snapshot_consistency", "warning", len(rows),
        f"{len(rows)} snapshot(s) reference a media item that no longer exists" if rows else "All snapshots are consistent",
        sample_ids=[row["id"] for row in rows],
    )


# ---------------------------------------------------------------------
# Database, cache, backups (mostly composing Part 13's Resource Manager)
# ---------------------------------------------------------------------

def check_database_integrity(conn: sqlite3.Connection) -> dict:
    from dorwy.jobs.resources import run_integrity_check

    result = run_integrity_check(conn)
    return _issue(
        "database_integrity", "critical", 0 if result["ok"] else 1,
        "Database integrity check passed" if result["ok"] else f"Integrity check failed: {'; '.join(result['messages'])}",
        repair_action=None if result["ok"] else "run_integrity_check",
    )


def check_cache_size(cache_dir: str | Path, max_mb: int = 2048) -> dict:
    from dorwy.jobs.resources import get_cache_breakdown

    breakdown = get_cache_breakdown(cache_dir)
    mb = breakdown["total_bytes"] / (1024 * 1024)
    over = mb > max_mb
    return _issue(
        "cache_size", "info", 1 if over else 0,
        f"Cache is {mb:.0f} MB, above the {max_mb} MB guideline" if over else f"Cache size is healthy ({mb:.0f} MB)",
        repair_action="clear_cache" if over else None,
    )


def check_backup_status(backups_dir: str | Path, max_age_days: int = 30) -> dict:
    from datetime import datetime

    from dorwy.jobs.resources import list_backups

    backups = list_backups(backups_dir)
    if not backups:
        return _issue("backup_status", "warning", 1, "No backup has ever been created", repair_action="create_backup")

    newest = datetime.fromisoformat(backups[0]["created_at"])
    age_days = (datetime.now() - newest).days
    overdue = age_days > max_age_days
    return _issue(
        "backup_status", "warning", 1 if overdue else 0,
        f"Most recent backup is {age_days} day(s) old (guideline: {max_age_days})" if overdue
        else f"Most recent backup is {age_days} day(s) old",
        repair_action="create_backup" if overdue else None,
    )
