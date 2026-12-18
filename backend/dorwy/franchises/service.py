"""Franchises — a movie "may belong to a Franchise" (Part 3: FRANCHISES).

Unlike collections (many-to-many, user-curated), a franchise is a
single classification a media item either belongs to or doesn't —
`media.franchise_id` is a plain nullable foreign key, so assigning one
is just an UPDATE, not a join-table insert.
"""

from __future__ import annotations

import sqlite3


def create_franchise(conn: sqlite3.Connection, name: str, description: str | None = None) -> dict:
    with conn:
        cursor = conn.execute(
            "INSERT INTO franchises (name, description) VALUES (?, ?)",
            (name, description),
        )
    row = conn.execute("SELECT * FROM franchises WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def get_franchise(conn: sqlite3.Connection, franchise_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM franchises WHERE id = ?", (franchise_id,)).fetchone()
    return dict(row) if row else None


def list_franchises(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT franchises.*,
               (SELECT COUNT(*) FROM media WHERE media.franchise_id = franchises.id) AS item_count
        FROM franchises
        ORDER BY franchises.name ASC
        """
    ).fetchall()
    return [dict(row) for row in rows]


def set_media_franchise(conn: sqlite3.Connection, media_id: int, franchise_id: int | None) -> dict:
    with conn:
        conn.execute(
            "UPDATE media SET franchise_id = ?, updated_at = datetime('now') WHERE id = ?",
            (franchise_id, media_id),
        )
    row = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
    return dict(row)


def list_media_by_franchise(conn: sqlite3.Connection, franchise_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM media WHERE franchise_id = ? AND hidden = 0 ORDER BY release_date ASC, sort_title ASC",
        (franchise_id,),
    ).fetchall()
    return [dict(row) for row in rows]
