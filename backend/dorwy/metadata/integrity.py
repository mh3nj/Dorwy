"""Verification scan (Part 6: IMPORT MODES — "Verification Scan: Checks
integrity.", and RECOVERY — "Unexpected shutdowns should never corrupt
data.").

Dorwy never deletes a `media` row just because its file went missing —
an external drive being unplugged is not the same as the user deleting
something. This module only *flags* what it finds; recovering (or
deliberately removing) a media item stays a manual decision.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def verify_media_files(conn: sqlite3.Connection) -> dict:
    """Check every referenced file still exists on disk.

    Newly-missing files get `missing_since` stamped with the current
    time; files that reappear (e.g. a drive was reconnected) have it
    cleared. Returns a small report rather than raising, since a
    missing file is an expected, recoverable situation, not an error.
    """
    rows = conn.execute(
        "SELECT id, media_id, absolute_path, missing_since FROM media_files"
    ).fetchall()

    newly_missing: list[int] = []
    recovered: list[int] = []

    with conn:
        for row in rows:
            exists = Path(row["absolute_path"]).exists()
            if not exists and row["missing_since"] is None:
                conn.execute(
                    "UPDATE media_files SET missing_since = datetime('now') WHERE id = ?",
                    (row["id"],),
                )
                newly_missing.append(row["media_id"])
            elif exists and row["missing_since"] is not None:
                conn.execute(
                    "UPDATE media_files SET missing_since = NULL WHERE id = ?",
                    (row["id"],),
                )
                recovered.append(row["media_id"])

    return {
        "checked": len(rows),
        "newly_missing_media_ids": newly_missing,
        "recovered_media_ids": recovered,
    }


def list_missing_media(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT media.id, media.title, media_files.absolute_path, media_files.missing_since
        FROM media_files
        JOIN media ON media.id = media_files.media_id
        WHERE media_files.missing_since IS NOT NULL
        ORDER BY media_files.missing_since DESC, media_files.id DESC
        """
    ).fetchall()
    return [dict(row) for row in rows]
