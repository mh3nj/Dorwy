"""Favorite scenes (Part 7: FAVORITE SCENES — "not bookmarks... they
represent memorable moments.") — a bookmark remembers *where you were*;
a favorite scene remembers *why a moment mattered*, which is why it
carries a reason and personal notes instead of a resume-playback flag.
"""

from __future__ import annotations

import sqlite3

from dorwy.notifications.service import notify
from dorwy.timeline.service import record_event


def add_favorite_scene(
    conn: sqlite3.Connection,
    media_id: int,
    timestamp_seconds: int | None = None,
    scene_name: str | None = None,
    screenshot_path: str | None = None,
    reason: str | None = None,
    personal_notes: str | None = None,
) -> dict:
    with conn:
        cursor = conn.execute(
            """
            INSERT INTO favorite_scenes
                (media_id, timestamp_seconds, scene_name, screenshot_path, reason, personal_notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (media_id, timestamp_seconds, scene_name, screenshot_path, reason, personal_notes),
        )
        scene_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO history (media_id, action) VALUES (?, 'favorite_scene_added')", (media_id,)
        )
        record_event(conn, media_id, "favorite_scene", timestamp_seconds=timestamp_seconds, icon="star")

    notify(
        conn,
        category="favorite_scenes",
        title="Favorite scene added",
        body=scene_name or reason,
        priority="low",
        media_id=media_id,
    )
    return get_favorite_scene(conn, scene_id)  # type: ignore[return-value]


def get_favorite_scene(conn: sqlite3.Connection, scene_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM favorite_scenes WHERE id = ?", (scene_id,)).fetchone()
    return dict(row) if row else None


def list_favorite_scenes(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT * FROM favorite_scenes WHERE media_id = ?
        ORDER BY COALESCE(timestamp_seconds, 0) ASC, created_at ASC, id ASC
        """,
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def remove_favorite_scene(conn: sqlite3.Connection, scene_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM favorite_scenes WHERE id = ?", (scene_id,))
