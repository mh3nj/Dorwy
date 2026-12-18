"""Personal ratings — append-only history (Part 3: PERSONAL RATINGS).

"Changing a rating creates a new record. Do not overwrite." Every call
to :func:`add_rating` inserts a fresh row; `media.current_rating` is
only a cached snapshot of the latest `overall` value so the library
grid can sort/filter without joining the full history every time.
"""

from __future__ import annotations

import sqlite3

from dorwy.timeline.service import record_event

RATING_FIELDS = (
    "overall",
    "story",
    "characters",
    "music",
    "visuals",
    "animation",
    "voice_acting",
    "comedy",
    "pacing",
    "ending",
    "rewatch_value",
    "originality",
    "emotional_impact",
    "technical_quality",
)


def add_rating(
    conn: sqlite3.Connection,
    media_id: int,
    comment: str | None = None,
    rated_at: str | None = None,
    **scores: float,
) -> dict:
    """`rated_at` backdates both the rating row's own timestamp and the
    paired `history` entry — for the normal "I'm rating this right
    now" call site, leave it unset and both default to `datetime('now')`
    the way they always have. It exists for importers backfilling
    ratings that genuinely happened in the past (see
    `importers/letterboxd.py`): without it, an imported rating from
    three years ago would show up as "rated today," which is simply
    wrong, not just imprecise — `notifications.list_anniversaries`
    does real date arithmetic against `history.created_at`, and a
    fabricated "just rated" timestamp would make every backfilled
    rating file into next year's anniversary list."""
    unknown = set(scores) - set(RATING_FIELDS)
    if unknown:
        raise ValueError(f"Unknown rating field(s): {sorted(unknown)}")

    columns = ["media_id", *scores.keys(), "comment"]
    values = [media_id, *scores.values(), comment]
    if rated_at:
        columns.append("rated_at")
        values.append(rated_at)
    placeholders = ", ".join("?" for _ in columns)

    with conn:
        cursor = conn.execute(
            f"INSERT INTO ratings ({', '.join(columns)}) VALUES ({placeholders})",
            values,
        )
        if "overall" in scores:
            conn.execute(
                "UPDATE media SET current_rating = ?, updated_at = datetime('now') WHERE id = ?",
                (scores["overall"], media_id),
            )
        if rated_at:
            conn.execute(
                "INSERT INTO history (media_id, action, created_at) VALUES (?, 'rated', ?)",
                (media_id, rated_at),
            )
        else:
            conn.execute(
                "INSERT INTO history (media_id, action) VALUES (?, 'rated')",
                (media_id,),
            )
        record_event(conn, media_id, "rating", icon="star")

    row = conn.execute("SELECT * FROM ratings WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def get_rating_history(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM ratings WHERE media_id = ? ORDER BY rated_at DESC, id DESC",
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def get_latest_rating(conn: sqlite3.Connection, media_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM ratings WHERE media_id = ? ORDER BY rated_at DESC, id DESC LIMIT 1",
        (media_id,),
    ).fetchone()
    return dict(row) if row else None
