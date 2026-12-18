"""Bookmarks — separate entities, many per media (Part 3 & Part 4: BOOKMARKS).

"One click: Continue." Only one bookmark per media item may be the
continue marker; setting a new one clears any previous one for that
same media so `HomeView`'s "Continue" shelf always has an unambiguous
answer.
"""

from __future__ import annotations

import sqlite3

from dorwy.notifications.service import notify
from dorwy.timeline.service import record_event


def add_bookmark(
    conn: sqlite3.Connection,
    media_id: int,
    timestamp_seconds: int,
    name: str | None = None,
    color: str | None = None,
    note: str | None = None,
    is_continue_marker: bool = False,
) -> dict:
    with conn:
        if is_continue_marker:
            conn.execute(
                "UPDATE bookmarks SET is_continue_marker = 0 WHERE media_id = ?",
                (media_id,),
            )
        cursor = conn.execute(
            """
            INSERT INTO bookmarks (media_id, timestamp_seconds, name, color, note, is_continue_marker)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (media_id, timestamp_seconds, name, color, note, 1 if is_continue_marker else 0),
        )
        conn.execute(
            "INSERT INTO history (media_id, action) VALUES (?, 'bookmarked')",
            (media_id,),
        )
        record_event(conn, media_id, "bookmark", timestamp_seconds=timestamp_seconds, icon="bookmark")

    notify(
        conn,
        category="bookmarks",
        title="Bookmark added",
        body=name,
        priority="low",
        media_id=media_id,
    )
    row = conn.execute("SELECT * FROM bookmarks WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def list_bookmarks(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM bookmarks WHERE media_id = ? ORDER BY created_at DESC, id DESC",
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def touch_bookmark(conn: sqlite3.Connection, bookmark_id: int) -> dict:
    """Update `last_accessed_at` — call this when the user hits "Continue"."""
    with conn:
        conn.execute(
            "UPDATE bookmarks SET last_accessed_at = datetime('now') WHERE id = ?",
            (bookmark_id,),
        )
    row = conn.execute("SELECT * FROM bookmarks WHERE id = ?", (bookmark_id,)).fetchone()
    if row is None:
        raise ValueError(f"No such bookmark: {bookmark_id}")
    return dict(row)


def list_continue_bookmarks(conn: sqlite3.Connection, limit: int = 12) -> list[dict]:
    """Every media item's active continue marker, most recently touched first —
    exactly what HomeView's "Continue" shelf needs (Part 4: HOME PAGE)."""
    rows = conn.execute(
        """
        SELECT bookmarks.*, media.title, media.media_type, media.poster_path
        FROM bookmarks
        JOIN media ON media.id = bookmarks.media_id
        WHERE bookmarks.is_continue_marker = 1 AND media.hidden = 0 AND media.archived = 0
        ORDER BY COALESCE(bookmarks.last_accessed_at, bookmarks.created_at) DESC, bookmarks.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_all_bookmarks(conn: sqlite3.Connection, limit: int = 200) -> list[dict]:
    """Every bookmark across the whole library, newest first — what the
    sidebar's "Bookmarks" section shows (Part 4: LEFT SIDEBAR)."""
    rows = conn.execute(
        """
        SELECT bookmarks.*, media.title, media.media_type, media.poster_path
        FROM bookmarks
        JOIN media ON media.id = bookmarks.media_id
        WHERE media.hidden = 0
        ORDER BY bookmarks.created_at DESC, bookmarks.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]
