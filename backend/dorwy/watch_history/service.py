"""Watch / listen history — append-only, one row per session (Part 3: WATCH HISTORY).

"Every time a user finishes... a session is logged. Sessions are never
edited or deleted, only added." A session that finishes at a high
completion percentage also drops a "milestone" timeline event, the
same way notes/ratings/bookmarks do.
"""

from __future__ import annotations

import sqlite3

from dorwy.timeline.service import record_event

MILESTONE_COMPLETION_THRESHOLD = 90.0


def record_watch_session(
    conn: sqlite3.Connection,
    media_id: int,
    started_at: str,
    finished_at: str | None = None,
    completion_percentage: float | None = None,
    player_used: str | None = None,
    occurred_at: str | None = None,
) -> dict:
    """`occurred_at` backdates the paired `history` row(s) — the
    `watch_history` row itself already carries its own real
    `started_at`/`finished_at`, but the `history` insert below has
    always defaulted to `datetime('now')`. For an importer backfilling
    sessions that genuinely happened years ago (see
    `importers/letterboxd.py`), leaving that as "now" would make
    `notifications.list_anniversaries` treat a years-old watch as
    having happened today — not a rounding error, a wrong answer. The
    normal live-playback call site doesn't pass this and keeps the old
    behavior exactly."""
    with conn:
        cursor = conn.execute(
            """
            INSERT INTO watch_history (media_id, started_at, finished_at, completion_percentage, player_used)
            VALUES (?, ?, ?, ?, ?)
            """,
            (media_id, started_at, finished_at, completion_percentage, player_used),
        )
        if occurred_at:
            conn.execute(
                "INSERT INTO history (media_id, action, created_at) VALUES (?, 'watched', ?)",
                (media_id, occurred_at),
            )
        else:
            conn.execute(
                "INSERT INTO history (media_id, action) VALUES (?, 'watched')",
                (media_id,),
            )
        if completion_percentage is not None and completion_percentage >= MILESTONE_COMPLETION_THRESHOLD:
            record_event(conn, media_id, "milestone", icon="check-circle")
            if occurred_at:
                conn.execute(
                    "INSERT INTO history (media_id, action, created_at) VALUES (?, 'completed', ?)",
                    (media_id, occurred_at),
                )
            else:
                conn.execute(
                    "INSERT INTO history (media_id, action) VALUES (?, 'completed')",
                    (media_id,),
                )

    row = conn.execute("SELECT * FROM watch_history WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def get_watch_history(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM watch_history WHERE media_id = ? ORDER BY started_at DESC, id DESC",
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_recently_watched(conn: sqlite3.Connection, limit: int = 12) -> list[dict]:
    """Most recent session per media item — what a "Recently Watched" shelf wants."""
    rows = conn.execute(
        """
        SELECT id, media_id, started_at, finished_at, completion_percentage,
               player_used, created_at, title, media_type, poster_path
        FROM (
            SELECT
                watch_history.*,
                media.title, media.media_type, media.poster_path,
                ROW_NUMBER() OVER (
                    PARTITION BY watch_history.media_id
                    ORDER BY watch_history.started_at DESC, watch_history.id DESC
                ) AS session_rank
            FROM watch_history
            JOIN media ON media.id = watch_history.media_id
            WHERE media.hidden = 0
        )
        WHERE session_rank = 1
        ORDER BY started_at DESC, id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]
