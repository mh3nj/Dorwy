"""Timeline events — Dorwy's "signature feature" (Part 4: TIMELINE).

Every bookmark, note, and rating a user adds also drops a row here, so
a media item's timeline is a single chronological feed rather than
something assembled by querying five tables at render time. Other
services call :func:`record_event` — nothing about *what* happened
lives in this module, only the append-only feed itself.
"""

from __future__ import annotations

import sqlite3


def record_event(
    conn: sqlite3.Connection,
    media_id: int,
    event_type: str,
    timestamp_seconds: int | None = None,
    icon: str | None = None,
    note_id: int | None = None,
    color: str | None = None,
) -> int:
    """Append one event. Callers are expected to be inside their own
    transaction already (this never commits on its own), so a timeline
    entry can never exist without the thing it describes, or vice
    versa.
    """
    cursor = conn.execute(
        """
        INSERT INTO timeline_events (media_id, event_type, timestamp_seconds, icon, note_id, color)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (media_id, event_type, timestamp_seconds, icon, note_id, color),
    )
    return cursor.lastrowid


def list_timeline(
    conn: sqlite3.Connection,
    media_id: int,
    event_types: list[str] | None = None,
    limit: int = 200,
) -> list[dict]:
    """Part 7: TIMELINE FILTERING — pass e.g. ["note", "quote"] to narrow
    the feed; omit for "Everything"."""
    if event_types:
        placeholders = ",".join("?" for _ in event_types)
        rows = conn.execute(
            f"""
            SELECT * FROM timeline_events
            WHERE media_id = ? AND event_type IN ({placeholders})
            ORDER BY COALESCE(timestamp_seconds, 0) ASC, created_at ASC, id ASC
            LIMIT ?
            """,
            (media_id, *event_types, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM timeline_events
            WHERE media_id = ?
            ORDER BY COALESCE(timestamp_seconds, 0) ASC, created_at ASC, id ASC
            LIMIT ?
            """,
            (media_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]
