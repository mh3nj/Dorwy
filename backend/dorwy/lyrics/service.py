"""Lyrics — plain and synced, per song, language-ready (Part 3: LYRICS)."""

from __future__ import annotations

import sqlite3

VALID_FORMATS = {"plain", "synced"}


def add_lyrics(
    conn: sqlite3.Connection,
    media_id: int,
    content: str,
    format: str = "plain",
    language: str | None = None,
) -> dict:
    if format not in VALID_FORMATS:
        raise ValueError(f"Unknown lyrics format: {format!r} (expected one of {sorted(VALID_FORMATS)})")

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO lyrics (media_id, format, language, content)
            VALUES (?, ?, ?, ?)
            """,
            (media_id, format, language, content),
        )
    row = conn.execute("SELECT * FROM lyrics WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def list_lyrics(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM lyrics WHERE media_id = ? ORDER BY created_at DESC, id DESC",
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def get_latest_lyrics(conn: sqlite3.Connection, media_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM lyrics WHERE media_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (media_id,),
    ).fetchone()
    return dict(row) if row else None
