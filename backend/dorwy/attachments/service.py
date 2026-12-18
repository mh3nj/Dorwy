"""Attachments — images, markdown, PDF, text, subtitles, lyrics, other
(Part 3: ATTACHMENTS).

Like `media_files`, an attachment only ever *references* a path on
disk — Dorwy doesn't copy user files into its own storage for this
MVP. (Part 2's `assets/` folder structure, for imported/generated
artwork, is a natural place to actually copy into later.)
"""

from __future__ import annotations

import sqlite3

VALID_TYPES = {"image", "markdown", "pdf", "text", "subtitle", "lyrics", "other"}


def add_attachment(
    conn: sqlite3.Connection,
    media_id: int,
    path: str,
    name: str,
    attachment_type: str = "other",
    size_bytes: int | None = None,
) -> dict:
    if attachment_type not in VALID_TYPES:
        raise ValueError(f"Unknown attachment type: {attachment_type!r} (expected one of {sorted(VALID_TYPES)})")

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO attachments (media_id, path, name, attachment_type, size_bytes)
            VALUES (?, ?, ?, ?, ?)
            """,
            (media_id, path, name, attachment_type, size_bytes),
        )
    row = conn.execute("SELECT * FROM attachments WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def list_attachments(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM attachments WHERE media_id = ? ORDER BY created_at DESC, id DESC",
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def remove_attachment(conn: sqlite3.Connection, attachment_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM attachments WHERE id = ?", (attachment_id,))
