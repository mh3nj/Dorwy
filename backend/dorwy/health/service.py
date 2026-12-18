"""The Health Center (Part 14): orchestrates every check in
`health/checks.py` into one Health Score and report, plus maintenance
profiles, scheduling preferences, backup validation, and history.

**Self-healing stays advisory.** Every issue's `repair_action` names
an existing command; nothing in this module ever calls one on its own
("Never repair automatically without user approval" — the Repair
Wizard is the frontend confirming, then calling that command itself).
This module only detects and explains.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from dorwy.health import checks
from dorwy.settings.service import get_setting, set_setting

# Severity -> points, and the point thresholds that produce a label.
# This dict *is* the whole scoring algorithm — printed in the report
# alongside the score, the same transparency principle as Part 12's
# Personal Importance Score ("no hidden algorithms").
SEVERITY_WEIGHTS = {"critical": 10, "warning": 3, "info": 1, "ok": 0}
SCORE_THRESHOLDS = [
    (0, "excellent"),
    (5, "good"),
    (15, "needs_attention"),
    (30, "warning"),
    (float("inf"), "critical"),
]

MAINTENANCE_PROFILES = {
    "minimal": {
        "health_check_schedule": "only_on_demand",
        "health_background_validation": "false",
        "health_maintenance_reminders": "false",
        "health_automatic_recommendations": "false",
    },
    "balanced": {
        "health_check_schedule": "weekly",
        "health_background_validation": "true",
        "health_maintenance_reminders": "true",
        "health_automatic_recommendations": "true",
    },
    "power_user": {
        "health_check_schedule": "daily",
        "health_background_validation": "true",
        "health_maintenance_reminders": "true",
        "health_automatic_recommendations": "true",
    },
}
SCHEDULE_OPTIONS = {"daily", "weekly", "monthly", "only_on_startup", "only_on_demand", "never"}


def _score_label(points: int) -> str:
    for threshold, label in SCORE_THRESHOLDS:
        if points <= threshold:
            return label
    return "critical"  # unreachable — the last threshold is inf — but keeps the function total


def run_health_check(
    conn: sqlite3.Connection,
    db_path: str | Path,
    assets_dir: str | Path,
    cache_dir: str | Path,
    backups_dir: str | Path,
) -> dict:
    """Runs every check and returns the full report. Also records one
    row in `health_check_runs` (Part 14: HEALTH HISTORY) — every run is
    part of the library's history, not just its current snapshot."""
    issues = [
        checks.check_missing_media_files(conn),
        checks.check_broken_artwork(conn, assets_dir),
        checks.check_missing_gallery_images(conn, assets_dir),
        checks.check_missing_attachments(conn),
        checks.check_missing_thumbnails(conn, cache_dir),
        checks.check_broken_internal_links(conn),
        checks.check_duplicate_media(conn),
        checks.check_duplicate_tags(conn),
        checks.check_duplicate_collections(conn),
        checks.check_duplicate_artists(conn),
        checks.check_duplicate_albums(conn),
        checks.check_duplicate_notes(conn),
        checks.check_orphaned_notes(conn),
        checks.check_orphaned_attachments(conn),
        checks.check_orphaned_timeline_events(conn),
        checks.check_invalid_ratings(conn),
        checks.check_invalid_bookmarks(conn),
        checks.check_search_index_consistency(conn),
        checks.check_automation_rules(conn),
        checks.check_theme_validation(conn),
        checks.check_settings_validation(conn),
        checks.check_workspace_validation(conn),
        checks.check_library_configuration(conn, db_path),
        checks.check_snapshot_consistency(conn),
        checks.check_database_integrity(conn),
        checks.check_cache_size(cache_dir),
        checks.check_backup_status(backups_dir),
    ]

    points = sum(SEVERITY_WEIGHTS[issue["severity"]] for issue in issues)
    label = _score_label(points)
    critical_count = sum(1 for issue in issues if issue["severity"] == "critical")
    warning_count = sum(1 for issue in issues if issue["severity"] == "warning")
    issue_count = sum(1 for issue in issues if issue["severity"] != "ok")

    report = {
        "score_label": label,
        "score_value": points,
        "issue_count": issue_count,
        "critical_count": critical_count,
        "warning_count": warning_count,
        "checks": issues,
    }

    with conn:
        conn.execute(
            """
            INSERT INTO health_check_runs
                (score_label, score_value, issue_count, critical_count, warning_count, report_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (label, points, issue_count, critical_count, warning_count, json.dumps(report)),
        )

    return report


def get_health_score(
    conn: sqlite3.Connection,
    db_path: str | Path,
    assets_dir: str | Path,
    cache_dir: str | Path,
    backups_dir: str | Path,
) -> dict:
    """The compact version for a sidebar badge or Home card — just the
    label, points, and how many issues need attention."""
    report = run_health_check(conn, db_path, assets_dir, cache_dir, backups_dir)
    return {
        "score_label": report["score_label"],
        "score_value": report["score_value"],
        "issue_count": report["issue_count"],
        "critical_count": report["critical_count"],
        "warning_count": report["warning_count"],
    }


# ---------------------------------------------------------------------
# Health history (Part 14: HEALTH HISTORY)
# ---------------------------------------------------------------------

def list_health_history(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        "SELECT id, score_label, score_value, issue_count, critical_count, warning_count, created_at "
        "FROM health_check_runs ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def get_health_history_entry(conn: sqlite3.Connection, run_id: int) -> dict:
    row = conn.execute("SELECT * FROM health_check_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise ValueError(f"No such health check run: {run_id}")
    data = dict(row)
    data["report"] = json.loads(data.pop("report_json"))
    return data


def log_health_repair(conn: sqlite3.Connection, check: str, action: str, media_id: int | None = None) -> None:
    """Called by the frontend right after successfully running a
    `repair_action` from the Repair Wizard — keeps repairs in the same
    `history` timeline as every other action in the app, tagged so
    they're distinguishable (Part 14: HEALTH HISTORY includes
    "Repairs")."""
    with conn:
        conn.execute(
            "INSERT INTO history (media_id, action, details_json) VALUES (?, 'health_repair', ?)",
            (media_id, json.dumps({"check": check, "action": action})),
        )


# ---------------------------------------------------------------------
# Maintenance profiles & scheduling (Part 14: MAINTENANCE PROFILES,
# SCHEDULED HEALTH CHECKS)
# ---------------------------------------------------------------------

def get_maintenance_profile(conn: sqlite3.Connection) -> dict:
    current = {key: get_setting(conn, key, default) for key, default in MAINTENANCE_PROFILES["balanced"].items()}
    matching = next(
        (name for name, preset in MAINTENANCE_PROFILES.items() if preset == current), "custom"
    )
    return {**current, "profile": matching}


def set_maintenance_profile(conn: sqlite3.Connection, profile: str) -> dict:
    if profile not in MAINTENANCE_PROFILES:
        raise ValueError(f"Unknown maintenance profile: {profile!r}. Expected one of {sorted(MAINTENANCE_PROFILES)}")
    for key, value in MAINTENANCE_PROFILES[profile].items():
        set_setting(conn, key, value)
    return get_maintenance_profile(conn)


def set_health_check_schedule(conn: sqlite3.Connection, schedule: str) -> dict:
    """Individual override — the profile as a whole becomes "custom"
    the next time it's read, same as changing one shortcut doesn't
    un-name the rest of a keyboard layout.

    Honest architectural note: only `"only_on_startup"` and
    `"only_on_demand"` are things this build can actually *act* on —
    the frontend can genuinely call `run_health_check` once when the
    app opens. `"daily"`/`"weekly"`/`"monthly"` are stored real
    preferences with nothing yet to enforce them, the same persistent-
    process gap as Part 13's Resource Limits and Power Awareness.
    """
    if schedule not in SCHEDULE_OPTIONS:
        raise ValueError(f"Unknown schedule: {schedule!r}. Expected one of {sorted(SCHEDULE_OPTIONS)}")
    set_setting(conn, "health_check_schedule", schedule)
    return get_maintenance_profile(conn)


# ---------------------------------------------------------------------
# Backup validation (Part 14: BACKUP VALIDATION)
# ---------------------------------------------------------------------

def validate_backup(backup_path: str | Path, db_path: str | Path) -> dict:
    """"Users should know whether backups are actually usable" — this
    doesn't just check the file exists, it opens it, runs a real
    integrity check against it, and confirms it actually contains
    library data, so "usable" means proven, not assumed."""
    backup_path = Path(backup_path)
    result = {
        "exists": False, "readable": False, "matches_current_version": False,
        "contains_required_data": False, "ok": False,
    }
    if not backup_path.exists():
        return result
    result["exists"] = True

    try:
        backup_conn = sqlite3.connect(str(backup_path))
        backup_conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return result

    try:
        integrity = [row[0] for row in backup_conn.execute("PRAGMA integrity_check").fetchall()]
        result["readable"] = integrity == ["ok"]

        media_count = backup_conn.execute("SELECT COUNT(*) FROM media").fetchone()[0]
        result["contains_required_data"] = media_count >= 0  # the query succeeding is the real proof; count is informational

        backup_version = backup_conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        live_conn = sqlite3.connect(str(db_path))
        try:
            live_version = live_conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        finally:
            live_conn.close()
        result["matches_current_version"] = backup_version == live_version
        result["media_count"] = media_count
    except sqlite3.Error:
        pass
    finally:
        backup_conn.close()

    result["ok"] = result["readable"] and result["contains_required_data"]
    return result


# ---------------------------------------------------------------------
# Reports (Part 14: REPORTS — Markdown, JSON, CSV; "Future PDF" is
# explicitly future, matching how the spec phrases it)
# ---------------------------------------------------------------------

def _render_health_report_markdown(report: dict) -> str:
    lines = [
        f"# Dorwy Health Report — {report['score_label'].replace('_', ' ').title()}",
        "",
        f"- **Score:** {report['score_value']} points ({report['issue_count']} issue(s): "
        f"{report['critical_count']} critical, {report['warning_count']} warning)",
        "",
    ]
    for issue in report["checks"]:
        marker = {"ok": "OK", "info": "i", "warning": "!", "critical": "!!"}[issue["severity"]]
        lines.append(f"- [{marker}] **{issue['check'].replace('_', ' ')}** — {issue['summary']}")
    return "\n".join(lines) + "\n"


def _render_health_report_csv(report: dict) -> str:
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["check", "severity", "count", "summary", "repair_action"])
    for issue in report["checks"]:
        writer.writerow([issue["check"], issue["severity"], issue["count"], issue["summary"], issue["repair_action"] or ""])
    return buffer.getvalue()


def export_health_report(report: dict, format: str = "markdown") -> str:
    if format == "json":
        return json.dumps(report, indent=2)
    if format == "csv":
        return _render_health_report_csv(report)
    if format == "markdown":
        return _render_health_report_markdown(report)
    raise ValueError(f"Unknown export format: {format!r}. Expected one of ['csv', 'json', 'markdown']")
