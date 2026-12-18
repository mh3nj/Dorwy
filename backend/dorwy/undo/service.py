"""Undo / redo (Part 10: UNDO & REDO — "Users should confidently
experiment. Undo history should survive accidental mistakes during the
current session.").

Scoped deliberately: this covers the media-level actions that are
cleanly, safely reversible on their own — favorite/pinned/archived/
hidden toggles, tagging, and collection membership. Notes already have
their own edit history and restore (Part 7), and ratings are
append-only by design (Part 3) — both are already "undoable" in a more
honest sense than a blind reverse-the-last-write would give them, so
they're intentionally not duplicated here. Deleting a rule, a
collection, or a media item outright isn't in this build's undo scope
either — see docs/ARCHITECTURE.md.

Every entry in `undo_log` knows how to reverse *and* re-apply itself
(the `payload_json` records the field/value or add/remove operation
either way), so :func:`undo` and :func:`redo` share one dispatch table
rather than needing two.
"""

from __future__ import annotations

import json
import sqlite3

from dorwy.collections import service as collections_service
from dorwy.library import service as library_service
from dorwy.tags import service as tags_service

TOGGLE_FIELDS = ("favorite", "pinned", "archived", "hidden")

_FIELD_SETTERS = {
    "favorite": library_service.set_favorite,
    "pinned": library_service.set_pinned,
    "archived": library_service.set_archived,
    "hidden": library_service.set_hidden,
}


def _apply_field_toggle(conn: sqlite3.Connection, payload: dict, *, value: bool) -> None:
    setter = _FIELD_SETTERS[payload["field"]]
    setter(conn, payload["media_id"], value)


def _apply_tag_operation(conn: sqlite3.Connection, payload: dict, *, forward: bool) -> None:
    do_add = payload["operation"] == "add" if forward else payload["operation"] != "add"
    if do_add:
        tags_service.tag_media(conn, payload["media_id"], payload["tag_name"])
    else:
        tags_service.untag_media(conn, payload["media_id"], payload["tag_name"])


def _apply_collection_operation(conn: sqlite3.Connection, payload: dict, *, forward: bool) -> None:
    do_add = payload["operation"] == "add" if forward else payload["operation"] != "add"
    if do_add:
        collections_service.add_media_to_collection(conn, payload["media_id"], payload["collection_id"])
    else:
        collections_service.remove_media_from_collection(conn, payload["media_id"], payload["collection_id"])


def record_undoable_action(
    conn: sqlite3.Connection, action_type: str, description: str, payload: dict
) -> None:
    """Push a new undoable action, clearing whatever redo history existed.

    Called from cli.py's command wrappers, right after the real action
    succeeds — the same place automation events are dispatched from,
    and for the same reason (see cli.py's module docstring).
    """
    with conn:
        conn.execute("DELETE FROM undo_log WHERE state = 'undone'")
        conn.execute(
            """
            INSERT INTO undo_log (action_type, description, payload_json, state)
            VALUES (?, ?, ?, 'active')
            """,
            (action_type, description, json.dumps(payload)),
        )


def _reverse(conn: sqlite3.Connection, action_type: str, payload: dict) -> None:
    if action_type == "media_field_toggle":
        _apply_field_toggle(conn, payload, value=payload["previous_value"])
    elif action_type == "media_tag":
        _apply_tag_operation(conn, payload, forward=False)
    elif action_type == "media_collection":
        _apply_collection_operation(conn, payload, forward=False)
    else:
        raise ValueError(f"Unknown undoable action_type: {action_type!r}")


def _reapply(conn: sqlite3.Connection, action_type: str, payload: dict) -> None:
    if action_type == "media_field_toggle":
        _apply_field_toggle(conn, payload, value=payload["new_value"])
    elif action_type == "media_tag":
        _apply_tag_operation(conn, payload, forward=True)
    elif action_type == "media_collection":
        _apply_collection_operation(conn, payload, forward=True)
    else:
        raise ValueError(f"Unknown undoable action_type: {action_type!r}")


def undo(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        "SELECT * FROM undo_log WHERE state = 'active' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return {"undone": False, "description": None}

    payload = json.loads(row["payload_json"])
    with conn:
        _reverse(conn, row["action_type"], payload)
        conn.execute("UPDATE undo_log SET state = 'undone' WHERE id = ?", (row["id"],))
    return {"undone": True, "description": row["description"]}


def redo(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        "SELECT * FROM undo_log WHERE state = 'undone' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return {"redone": False, "description": None}

    payload = json.loads(row["payload_json"])
    with conn:
        _reapply(conn, row["action_type"], payload)
        conn.execute("UPDATE undo_log SET state = 'active' WHERE id = ?", (row["id"],))
    return {"redone": True, "description": row["description"]}


def get_undo_state(conn: sqlite3.Connection) -> dict:
    next_undo = conn.execute(
        "SELECT description FROM undo_log WHERE state = 'active' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    next_redo = conn.execute(
        "SELECT description FROM undo_log WHERE state = 'undone' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return {
        "can_undo": next_undo is not None,
        "next_undo_description": next_undo["description"] if next_undo else None,
        "can_redo": next_redo is not None,
        "next_redo_description": next_redo["description"] if next_redo else None,
    }
