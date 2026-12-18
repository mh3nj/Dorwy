"""Duplicate detection (Part 6: DUPLICATE DETECTION).

"Never merge automatically. Always ask the user." This module only
ever *reports* candidate groups — nothing here mutates the library.
"""

from __future__ import annotations

import sqlite3


def find_possible_duplicates(conn: sqlite3.Connection) -> list[dict]:
    """Group active media items that share a normalized title.

    Title matching is case/whitespace-insensitive via `sort_title`
    (already normalized at import time). A same release year or
    matching runtime raises confidence but isn't required to surface a
    candidate — better to show the user a borderline pair than hide a
    real duplicate.
    """
    rows = conn.execute(
        """
        SELECT id, title, sort_title, release_date, runtime_seconds, media_type
        FROM media
        WHERE archived = 0 AND hidden = 0 AND sort_title IS NOT NULL
        ORDER BY sort_title
        """
    ).fetchall()

    groups: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        key = (row["sort_title"], row["media_type"])
        groups.setdefault(key, []).append(dict(row))

    duplicates = []
    for (sort_title, media_type), items in groups.items():
        if len(items) < 2:
            continue
        same_year = len({item["release_date"] for item in items if item["release_date"]}) <= 1
        same_runtime = len({item["runtime_seconds"] for item in items if item["runtime_seconds"]}) <= 1
        duplicates.append(
            {
                "sort_title": sort_title,
                "media_type": media_type,
                "items": items,
                "same_release_date": same_year,
                "same_runtime": same_runtime,
            }
        )

    return duplicates
