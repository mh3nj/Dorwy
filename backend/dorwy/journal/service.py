"""Journal entries and Memories (Part 7: JOURNAL MODE, MEMORIES).

"Journal entries are NOT tied to timestamps. They describe memories,
thoughts, experiences, growth." Memories share the same shape — the
spec's own examples for each ("Watched this during university" vs.
"First movie I watched after graduation") read the same way — so both
live in one table, distinguished only by `entry_type`.

Edit history follows the same never-overwrite rule as Notes (Part 7:
REVISION HISTORY lists Journal Entries explicitly alongside Notes and
Quotes).
"""

from __future__ import annotations

import sqlite3

from dorwy.notifications.service import notify
from dorwy.tags.service import get_or_create_tag
from dorwy.timeline.service import record_event

ENTRY_TYPES = {"journal", "memory"}

_ICONS = {"journal": "book-open", "memory": "sparkles"}
_HISTORY_ACTIONS = {"journal": "journaled", "memory": "remembered"}


def _require_known_type(entry_type: str) -> None:
    if entry_type not in ENTRY_TYPES:
        raise ValueError(f"Unknown entry_type: {entry_type!r}. Expected one of {sorted(ENTRY_TYPES)}")


def add_journal_entry(
    conn: sqlite3.Connection,
    media_id: int,
    content: str,
    entry_type: str = "journal",
    title: str | None = None,
    entry_date: str | None = None,
    mood: str | None = None,
    rating_snapshot: float | None = None,
) -> dict:
    _require_known_type(entry_type)

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO journal_entries
                (media_id, entry_type, title, entry_date, content, mood, rating_snapshot)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (media_id, entry_type, title, entry_date, content, mood, rating_snapshot),
        )
        entry_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO history (media_id, action) VALUES (?, ?)",
            (media_id, _HISTORY_ACTIONS[entry_type]),
        )
        record_event(conn, media_id, entry_type, icon=_ICONS[entry_type])

    preview = content if len(content) <= 80 else content[:77] + "..."
    notify(
        conn,
        category="journal_entries",
        title=title or ("New journal entry" if entry_type == "journal" else "New memory"),
        body=preview,
        priority="low",
        media_id=media_id,
    )
    return get_journal_entry(conn, entry_id)  # type: ignore[return-value]


def get_journal_entry(conn: sqlite3.Connection, entry_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM journal_entries WHERE id = ?", (entry_id,)).fetchone()
    return dict(row) if row else None


def list_journal_entries(
    conn: sqlite3.Connection, media_id: int, entry_type: str | None = None
) -> list[dict]:
    if entry_type is not None:
        _require_known_type(entry_type)
        rows = conn.execute(
            """
            SELECT * FROM journal_entries WHERE media_id = ? AND entry_type = ?
            ORDER BY created_at ASC, id ASC
            """,
            (media_id, entry_type),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM journal_entries WHERE media_id = ? ORDER BY created_at ASC, id ASC",
            (media_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def edit_journal_entry(conn: sqlite3.Connection, entry_id: int, content: str) -> dict:
    """Part 7: EDIT HISTORY — the text being replaced is archived first, never lost."""
    current = get_journal_entry(conn, entry_id)
    if current is None:
        raise ValueError(f"No such journal entry: {entry_id}")

    with conn:
        conn.execute(
            "INSERT INTO journal_entry_revisions (journal_entry_id, content) VALUES (?, ?)",
            (entry_id, current["content"]),
        )
        conn.execute(
            "UPDATE journal_entries SET content = ?, updated_at = datetime('now') WHERE id = ?",
            (content, entry_id),
        )
    return get_journal_entry(conn, entry_id)  # type: ignore[return-value]


def get_journal_entry_revisions(conn: sqlite3.Connection, entry_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM journal_entry_revisions WHERE journal_entry_id = ? ORDER BY edited_at ASC, id ASC",
        (entry_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def tag_journal_entry(conn: sqlite3.Connection, entry_id: int, tag_name: str) -> dict:
    with conn:
        tag_id = get_or_create_tag(conn, tag_name)
        conn.execute(
            "INSERT OR IGNORE INTO journal_entry_tags (journal_entry_id, tag_id) VALUES (?, ?)",
            (entry_id, tag_id),
        )
    row = conn.execute("SELECT * FROM tags WHERE id = ?", (tag_id,)).fetchone()
    return dict(row)


def list_tags_for_journal_entry(conn: sqlite3.Connection, entry_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT tags.* FROM tags
        JOIN journal_entry_tags ON journal_entry_tags.tag_id = tags.id
        WHERE journal_entry_tags.journal_entry_id = ?
        ORDER BY tags.name ASC
        """,
        (entry_id,),
    ).fetchall()
    return [dict(row) for row in rows]
