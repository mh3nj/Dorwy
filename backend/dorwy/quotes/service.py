"""Quotes — their own entity, not a kind of Note (Part 7: QUOTES:
"Quotes deserve their own entity."). Revision history applies here
too, same as Notes and Journal Entries.
"""

from __future__ import annotations

import sqlite3

from dorwy.notifications.service import notify
from dorwy.timeline.service import record_event


def add_quote(
    conn: sqlite3.Connection,
    media_id: int,
    quote_text: str,
    timestamp_seconds: int | None = None,
    speaker: str | None = None,
    context: str | None = None,
    personal_thoughts: str | None = None,
) -> dict:
    with conn:
        cursor = conn.execute(
            """
            INSERT INTO quotes (media_id, quote_text, timestamp_seconds, speaker, context, personal_thoughts)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (media_id, quote_text, timestamp_seconds, speaker, context, personal_thoughts),
        )
        quote_id = cursor.lastrowid
        conn.execute("INSERT INTO history (media_id, action) VALUES (?, 'quoted')", (media_id,))
        record_event(conn, media_id, "quote", timestamp_seconds=timestamp_seconds, icon="quote")

    return get_quote(conn, quote_id)  # type: ignore[return-value]


def get_quote(conn: sqlite3.Connection, quote_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
    return dict(row) if row else None


def list_quotes(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    """Part 7: FAVORITE — favorites first, otherwise chronological."""
    rows = conn.execute(
        """
        SELECT * FROM quotes WHERE media_id = ?
        ORDER BY favorite DESC, COALESCE(timestamp_seconds, 0) ASC, created_at ASC, id ASC
        """,
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def edit_quote(conn: sqlite3.Connection, quote_id: int, quote_text: str) -> dict:
    current = get_quote(conn, quote_id)
    if current is None:
        raise ValueError(f"No such quote: {quote_id}")

    with conn:
        conn.execute(
            "INSERT INTO quote_revisions (quote_id, quote_text) VALUES (?, ?)",
            (quote_id, current["quote_text"]),
        )
        conn.execute(
            "UPDATE quotes SET quote_text = ?, updated_at = datetime('now') WHERE id = ?",
            (quote_text, quote_id),
        )
    return get_quote(conn, quote_id)  # type: ignore[return-value]


def get_quote_revisions(conn: sqlite3.Connection, quote_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM quote_revisions WHERE quote_id = ? ORDER BY edited_at ASC, id ASC",
        (quote_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def toggle_quote_favorite(conn: sqlite3.Connection, quote_id: int) -> dict:
    quote = get_quote(conn, quote_id)
    if quote is None:
        raise ValueError(f"No such quote: {quote_id}")
    becoming_favorite = not quote["favorite"]
    with conn:
        conn.execute(
            "UPDATE quotes SET favorite = ?, updated_at = datetime('now') WHERE id = ?",
            (1 if becoming_favorite else 0, quote_id),
        )
    if becoming_favorite:
        preview = quote["quote_text"]
        if len(preview) > 80:
            preview = preview[:77] + "..."
        notify(
            conn,
            category="favorite_quotes",
            title="Quote favorited",
            body=preview,
            priority="low",
            media_id=quote["media_id"],
        )
    return get_quote(conn, quote_id)  # type: ignore[return-value]
