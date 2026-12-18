"""Per-field metadata confidence, ownership, locking and history.

This is the structural core of Part 6 (METADATA ENGINE): "The user is
always the final authority... Manual edits are decisions... Never
overwrite user edits automatically."

Every editable field on a `media` row can carry its own confidence
(verified / imported / guessed / missing), owner (who last set it),
and lock state (frozen against future automatic changes) — tracked in
`field_metadata`, one row per (media_id, field_name). Every change,
automatic or manual, is also recorded in `metadata_history`, which is
never overwritten.
"""

from __future__ import annotations

import sqlite3

# Only scalar `media` columns are covered here. Genres/tags/collections/
# people are relationships with their own tables and their own
# add/remove semantics — see Part 6's own MANUAL EDITING list, which
# groups those separately from the scalar fields below.
EDITABLE_FIELDS = {
    "title",
    "original_title",
    "sort_title",
    "description",
    "release_date",
    "runtime_seconds",
    "language",
    "country",
    "poster_path",
    "backdrop_path",
}

CONFIDENCE_LEVELS = ("verified", "imported", "guessed", "missing")
OWNERS = ("user", "importer", "metadata_source", "migration", "plugin")


class FieldLockedError(ValueError):
    """Raised when an automatic write targets a field the user has locked."""


def _require_known_field(field_name: str) -> None:
    if field_name not in EDITABLE_FIELDS:
        raise ValueError(f"'{field_name}' is not an editable metadata field")


def get_field_states(conn: sqlite3.Connection, media_id: int) -> dict:
    """Return {field_name: {confidence, owner, locked, updated_at}} for a media item.

    Fields with no row yet are reported as confidence='missing',
    owner='importer', locked=False, so the UI always has something to
    render (Part 6: MISSING METADATA — "should never be hidden").
    """
    rows = conn.execute(
        "SELECT * FROM field_metadata WHERE media_id = ?", (media_id,)
    ).fetchall()
    states = {
        field: {"confidence": "missing", "owner": "importer", "locked": False, "updated_at": None}
        for field in EDITABLE_FIELDS
    }
    for row in rows:
        states[row["field_name"]] = {
            "confidence": row["confidence"],
            "owner": row["owner"],
            "locked": bool(row["locked"]),
            "updated_at": row["updated_at"],
        }
    return states


def is_locked(conn: sqlite3.Connection, media_id: int, field_name: str) -> bool:
    row = conn.execute(
        "SELECT locked FROM field_metadata WHERE media_id = ? AND field_name = ?",
        (media_id, field_name),
    ).fetchone()
    return bool(row and row["locked"])


def set_field(
    conn: sqlite3.Connection,
    media_id: int,
    field_name: str,
    value,
    source: str,
    confidence: str,
    reason: str | None = None,
) -> dict:
    """Set one field on a media item, tracking confidence/owner/history.

    ``source == "user"`` always wins, even over a locked field — locking
    protects a field from *automatic* rescans, never from the user who
    owns the library. Any other source is rejected outright if the
    field is locked.
    """
    _require_known_field(field_name)
    if source not in OWNERS:
        raise ValueError(f"Unknown source: {source!r}")
    if confidence not in CONFIDENCE_LEVELS:
        raise ValueError(f"Unknown confidence level: {confidence!r}")

    if source != "user" and is_locked(conn, media_id, field_name):
        raise FieldLockedError(
            f"Field '{field_name}' is locked on media {media_id}; only the user can change it"
        )

    row = conn.execute(f"SELECT {field_name} FROM media WHERE id = ?", (media_id,)).fetchone()
    if row is None:
        raise ValueError(f"No such media item: {media_id}")
    previous_value = row[field_name]

    with conn:
        conn.execute(
            f"UPDATE media SET {field_name} = ?, updated_at = datetime('now') WHERE id = ?",
            (value, media_id),
        )
        conn.execute(
            """
            INSERT INTO field_metadata (media_id, field_name, confidence, owner, updated_at)
            VALUES (?, ?, ?, ?, datetime('now'))
            ON CONFLICT(media_id, field_name) DO UPDATE SET
                confidence = excluded.confidence,
                owner = excluded.owner,
                updated_at = excluded.updated_at
            """,
            (media_id, field_name, confidence, source),
        )
        conn.execute(
            """
            INSERT INTO metadata_history (media_id, field_name, previous_value, new_value, source, reason)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (media_id, field_name, previous_value, value, source, reason),
        )
        if field_name == "title":
            conn.execute(
                "INSERT INTO history (media_id, action) VALUES (?, 'updated_metadata')",
                (media_id,),
            )

    return get_field_states(conn, media_id)[field_name]


def set_field_from_user(
    conn: sqlite3.Connection, media_id: int, field_name: str, value, reason: str | None = None
) -> dict:
    """Convenience wrapper: a manual user edit is always 'verified' and always wins."""
    return set_field(conn, media_id, field_name, value, source="user", confidence="verified", reason=reason)


def set_field_guess(
    conn: sqlite3.Connection,
    media_id: int,
    field_name: str,
    value,
    owner: str = "importer",
    confidence: str = "guessed",
    reason: str | None = None,
) -> dict | None:
    """Set a field from an automatic source, silently skipping locked fields.

    Returns ``None`` (instead of raising) when the field is locked, since
    callers like the scanner process many files in a loop and a locked
    field on one of them should never abort the whole run.
    """
    try:
        return set_field(conn, media_id, field_name, value, source=owner, confidence=confidence, reason=reason)
    except FieldLockedError:
        return None


def lock_field(conn: sqlite3.Connection, media_id: int, field_name: str) -> dict:
    _require_known_field(field_name)
    with conn:
        conn.execute(
            """
            INSERT INTO field_metadata (media_id, field_name, locked, updated_at)
            VALUES (?, ?, 1, datetime('now'))
            ON CONFLICT(media_id, field_name) DO UPDATE SET locked = 1, updated_at = excluded.updated_at
            """,
            (media_id, field_name),
        )
    return get_field_states(conn, media_id)[field_name]


def unlock_field(conn: sqlite3.Connection, media_id: int, field_name: str) -> dict:
    _require_known_field(field_name)
    with conn:
        conn.execute(
            """
            INSERT INTO field_metadata (media_id, field_name, locked, updated_at)
            VALUES (?, ?, 0, datetime('now'))
            ON CONFLICT(media_id, field_name) DO UPDATE SET locked = 0, updated_at = excluded.updated_at
            """,
            (media_id, field_name),
        )
    return get_field_states(conn, media_id)[field_name]


def get_field_history(conn: sqlite3.Connection, media_id: int, field_name: str | None = None) -> list[dict]:
    # `changed_at` only has one-second resolution (SQLite's datetime('now')),
    # so two edits in the same second need `id DESC` as a tiebreaker — ids
    # are assigned in strict insert order, timestamps aren't granular enough
    # to be.
    if field_name is not None:
        rows = conn.execute(
            """
            SELECT * FROM metadata_history
            WHERE media_id = ? AND field_name = ?
            ORDER BY changed_at DESC, id DESC
            """,
            (media_id, field_name),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM metadata_history WHERE media_id = ? ORDER BY changed_at DESC, id DESC",
            (media_id,),
        ).fetchall()
    return [dict(row) for row in rows]
