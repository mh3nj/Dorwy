"""History — read access to the append-only action log (Part 3: HISTORY).

Every mutating call across the other services already writes here
(`INSERT INTO history ...`); this module only ever reads. Nothing here
deletes a row — the audit trail "should never be silently deleted",
so there is deliberately no `delete_history_entry` function.
"""

from __future__ import annotations

import sqlite3


def list_recent_history(conn: sqlite3.Connection, limit: int = 100) -> list[dict]:
    """A scrollable feed of everything that's happened, newest first —
    what the sidebar's "History" section shows (Part 4: LEFT SIDEBAR)."""
    rows = conn.execute(
        """
        SELECT history.*, media.title, media.media_type
        FROM history
        LEFT JOIN media ON media.id = history.media_id
        ORDER BY history.created_at DESC, history.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_history_for_media(conn: sqlite3.Connection, media_id: int, limit: int = 100) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM history WHERE media_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
        (media_id, limit),
    ).fetchall()
    return [dict(row) for row in rows]
