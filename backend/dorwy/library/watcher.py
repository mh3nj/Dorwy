"""Incremental watched-folder synchronization for Dorwy libraries."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from dorwy.library import roots as library_roots
from dorwy.library import scanner as library_scanner
from dorwy.metadata import integrity as integrity_service
from dorwy.settings import service as settings_service


def get_watch_config(conn: sqlite3.Connection) -> dict:
    enabled = settings_service.get_setting(conn, "auto_watch_folders", "false") == "true"
    raw_interval = settings_service.get_setting(conn, "auto_watch_interval_minutes", "15") or "15"
    try:
        interval_minutes = max(1, int(raw_interval))
    except ValueError:
        interval_minutes = 15
    last_sync_at = settings_service.get_setting(conn, "last_folder_sync_at")
    return {
        "enabled": enabled,
        "interval_minutes": interval_minutes,
        "last_sync_at": last_sync_at,
    }


def set_watch_config(conn: sqlite3.Connection, enabled: bool, interval_minutes: int = 15) -> dict:
    clamped = max(1, min(1440, int(interval_minutes)))
    settings_service.set_setting(conn, "auto_watch_folders", "true" if enabled else "false")
    settings_service.set_setting(conn, "auto_watch_interval_minutes", str(clamped))
    return get_watch_config(conn)


def sync_watched_folders(
    conn: sqlite3.Connection,
    assets_dir: str | Path | None = None,
) -> dict:
    """Re-scan every existing imported root idempotently and verify file paths."""
    roots = library_roots.list_imported_roots(conn)
    root_reports: list[dict] = []
    total_added = 0
    total_restored = 0
    total_scanned = 0
    synced_roots = 0

    for root in roots:
        if not root["exists_on_disk"]:
            root_reports.append(
                {
                    "root_path": root["root_path"],
                    "status": "missing_on_disk",
                    "added": 0,
                    "scanned": 0,
                }
            )
            continue

        hint_row = conn.execute(
            """
            SELECT media_type_hint
            FROM import_runs
            WHERE source_path = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (root["root_path"],),
        ).fetchone()
        media_type = hint_row["media_type_hint"] if hint_row else "unknown"

        scan_res = library_scanner.scan_folder(
            conn,
            root["root_path"],
            media_type=media_type,
            assets_dir=assets_dir,
        )
        synced_roots += 1
        total_added += scan_res.added
        total_restored += scan_res.restored_count
        total_scanned += scan_res.scanned
        root_reports.append(
            {
                "root_path": root["root_path"],
                "status": "synced",
                "added": scan_res.added,
                "restored": scan_res.restored_count,
                "scanned": scan_res.scanned,
            }
        )

    integrity_report = integrity_service.verify_media_files(conn)
    synced_at = datetime.now(timezone.utc).isoformat()
    settings_service.set_setting(conn, "last_folder_sync_at", synced_at)

    return {
        "synced_roots": synced_roots,
        "total_added": total_added,
        "total_restored": total_restored,
        "total_scanned": total_scanned,
        "missing_detected": integrity_report.get("newly_missing_count", 0),
        "synced_at": synced_at,
        "root_reports": root_reports,
    }
