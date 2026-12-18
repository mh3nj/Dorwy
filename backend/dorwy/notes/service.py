"""Notes — first-class objects with threaded replies (Part 3 & Part 4).

"Replies are limited to three levels. The database should enforce this
through application logic." — this module is that application logic;
the CHECK constraint in the schema is the second line of defence.
"""

from __future__ import annotations

import sqlite3

from dorwy.notifications.service import notify
from dorwy.timeline.service import record_event

MAX_DEPTH = 2  # three levels total: 0, 1, 2


class MaxReplyDepthError(ValueError):
    """Raised when a reply would exceed the three-level limit."""


def add_note(
    conn: sqlite3.Connection,
    media_id: int,
    markdown_content: str,
    parent_note_id: int | None = None,
    timestamp_seconds: int | None = None,
) -> dict:
    depth = 0
    if parent_note_id is not None:
        parent = conn.execute(
            "SELECT depth, media_id FROM notes WHERE id = ?", (parent_note_id,)
        ).fetchone()
        if parent is None:
            raise ValueError(f"No such parent note: {parent_note_id}")
        if parent["media_id"] != media_id:
            raise ValueError("Replies must belong to the same media item as their parent")
        if parent["depth"] >= MAX_DEPTH:
            raise MaxReplyDepthError(
                f"Notes support at most {MAX_DEPTH + 1} levels of replies"
            )
        depth = parent["depth"] + 1

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO notes (media_id, parent_note_id, depth, timestamp_seconds, markdown_content)
            VALUES (?, ?, ?, ?, ?)
            """,
            (media_id, parent_note_id, depth, timestamp_seconds, markdown_content),
        )
        note_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO history (media_id, action) VALUES (?, 'commented')",
            (media_id,),
        )
        record_event(
            conn,
            media_id,
            "comment",
            timestamp_seconds=timestamp_seconds,
            icon="message-square",
            note_id=note_id,
        )

    preview = markdown_content if len(markdown_content) <= 80 else markdown_content[:77] + "..."
    notify(
        conn,
        category="replies" if parent_note_id is not None else "comments",
        title="New reply to a note" if parent_note_id is not None else "New note added",
        body=preview,
        priority="low",
        media_id=media_id,
    )
    return get_note(conn, note_id)  # type: ignore[return-value]


def get_note(conn: sqlite3.Connection, note_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    return dict(row) if row else None


def edit_note(conn: sqlite3.Connection, note_id: int, markdown_content: str) -> dict:
    """Part 7: EDIT HISTORY — "Editing a note should never silently
    overwrite. Store revision history." The text being replaced is
    archived to `note_revisions` before the update, so nothing is lost."""
    current = get_note(conn, note_id)
    if current is None:
        raise ValueError(f"No such note: {note_id}")

    with conn:
        conn.execute(
            "INSERT INTO note_revisions (note_id, markdown_content) VALUES (?, ?)",
            (note_id, current["markdown_content"]),
        )
        conn.execute(
            "UPDATE notes SET markdown_content = ?, updated_at = datetime('now') WHERE id = ?",
            (markdown_content, note_id),
        )
    return get_note(conn, note_id)  # type: ignore[return-value]


def get_note_revisions(conn: sqlite3.Connection, note_id: int) -> list[dict]:
    """Oldest first, so the sequence reads top-to-bottom like a history — the
    current text (not included here) is always whatever `get_note` returns."""
    rows = conn.execute(
        "SELECT * FROM note_revisions WHERE note_id = ? ORDER BY edited_at ASC, id ASC",
        (note_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def restore_note_revision(conn: sqlite3.Connection, note_id: int, revision_id: int) -> dict:
    """Bring back an old version. This is just `edit_note` with the
    revision's text — the version being replaced (even if it's the
    "current" one) is archived first, same as any other edit, so
    restoring is never a dead end."""
    revision = conn.execute(
        "SELECT * FROM note_revisions WHERE id = ? AND note_id = ?", (revision_id, note_id)
    ).fetchone()
    if revision is None:
        raise ValueError(f"No such revision {revision_id} for note {note_id}")
    return edit_note(conn, note_id, revision["markdown_content"])


def toggle_note_pinned(conn: sqlite3.Connection, note_id: int) -> dict:
    note = get_note(conn, note_id)
    if note is None:
        raise ValueError(f"No such note: {note_id}")
    becoming_pinned = not note["pinned"]
    with conn:
        conn.execute(
            "UPDATE notes SET pinned = ?, updated_at = datetime('now') WHERE id = ?",
            (1 if becoming_pinned else 0, note_id),
        )
    if becoming_pinned:
        preview = note["markdown_content"]
        if len(preview) > 80:
            preview = preview[:77] + "..."
        notify(
            conn,
            category="pinned_notes",
            title="Note pinned",
            body=preview,
            priority="low",
            media_id=note["media_id"],
        )
    return get_note(conn, note_id)  # type: ignore[return-value]


def toggle_note_favorite(conn: sqlite3.Connection, note_id: int) -> dict:
    """Part 7: PINNED NOTES vs. FAVORITE NOTES — "Pinned = Temporary
    importance. Favorite = Permanent importance." Two different toggles
    on purpose, not one "important" flag."""
    note = get_note(conn, note_id)
    if note is None:
        raise ValueError(f"No such note: {note_id}")
    with conn:
        conn.execute(
            "UPDATE notes SET favorite = ?, updated_at = datetime('now') WHERE id = ?",
            (0 if note["favorite"] else 1, note_id),
        )
    return get_note(conn, note_id)  # type: ignore[return-value]


def list_notes(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    """Return every note for a media item as parent-then-replies threads,
    with pinned threads first (Part 7: PINNED NOTES — "Pinned notes
    always appear first"). Pinning applies at the thread root: pinning a
    reply doesn't detach it from its parent, the whole thread moves
    together, and replies always stay chronological under their parent.
    """
    rows = conn.execute(
        "SELECT * FROM notes WHERE media_id = ? ORDER BY created_at ASC, id ASC",
        (media_id,),
    ).fetchall()
    notes = [dict(row) for row in rows]

    by_parent: dict[int | None, list[dict]] = {}
    for note in notes:
        by_parent.setdefault(note["parent_note_id"], []).append(note)

    roots = by_parent.get(None, [])
    roots.sort(key=lambda note: (0 if note["pinned"] else 1, note["created_at"], note["id"]))

    ordered: list[dict] = []

    def add_with_replies(note: dict) -> None:
        ordered.append(note)
        for reply in by_parent.get(note["id"], []):
            add_with_replies(reply)

    for root in roots:
        add_with_replies(root)

    return ordered
