"""Ambient notifications (Part 8: NOTIFICATION SYSTEM, NOTIFICATION
DESIGN, NOTIFICATION CATEGORIES, NOTIFICATION PRIORITY, QUIET MODE).

"Notifications should never interrupt the user. Never steal focus.
Never pause media. Never force interaction." This module only ever
appends rows to an in-app feed — nothing here can pop a blocking
dialog or steal window focus by construction. What the *UI* does with
that feed (fade a small toast in and out, per NOTIFICATION DESIGN) is
`src/components/NotificationCenter.tsx`'s job, not this one's.

Every category is independently toggle-able (`notification_preferences`).
Quiet Mode is evaluated on demand from a JSON blob in `settings` — there
is no background scheduler yet (that's Part 13's Job System), so "quiet
between 9pm and 8am" is checked at the moment a notification would be
created, not pushed automatically.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, time as dt_time

# Categories this build can genuinely trigger, each tied to a real
# service call (see the "notify(...)" call sites in bookmarks, notes,
# journal, favorite_scenes, quotes, snapshots, library/scanner,
# plugins/service.py's auto-disable-on-repeated-error path,
# plugins/runtime.py's create_notification plugin action, and
# notifications/digest.py's daily digest).
# The spec's own category list (Part 8: NOTIFICATION CATEGORIES) also
# names a few this build deliberately doesn't attempt yet — see
# docs/ARCHITECTURE.md for why (they need a backup system that doesn't
# exist yet, or are about media a person hasn't recorded anywhere):
#   learning_reminders, course_notes, backup_finished, favorite_lyrics
DEFAULT_CATEGORIES = (
    "bookmarks",
    "pinned_notes",
    "comments",
    "replies",
    "journal_entries",
    "favorite_scenes",
    "favorite_quotes",
    "history_events",
    "import_finished",
    "metadata_review",
    "artwork_missing",
    "snapshot_created",
    "plugin_errors",
    "plugin_notifications",
    "daily_digest",
)

PRIORITIES = ("low", "normal", "important", "critical")


def _require_known_priority(priority: str) -> None:
    if priority not in PRIORITIES:
        raise ValueError(f"Unknown priority: {priority!r}. Expected one of {PRIORITIES}")


# ---------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------

def get_preferences(conn: sqlite3.Connection) -> dict[str, bool]:
    """Every known category, defaulting to enabled if no row exists yet."""
    rows = conn.execute("SELECT category, enabled FROM notification_preferences").fetchall()
    overrides = {row["category"]: bool(row["enabled"]) for row in rows}
    return {category: overrides.get(category, True) for category in DEFAULT_CATEGORIES}


def set_preference(conn: sqlite3.Connection, category: str, enabled: bool) -> dict[str, bool]:
    with conn:
        conn.execute(
            """
            INSERT INTO notification_preferences (category, enabled) VALUES (?, ?)
            ON CONFLICT(category) DO UPDATE SET enabled = excluded.enabled
            """,
            (category, 1 if enabled else 0),
        )
    return get_preferences(conn)


def _category_enabled(conn: sqlite3.Connection, category: str) -> bool:
    row = conn.execute(
        "SELECT enabled FROM notification_preferences WHERE category = ?", (category,)
    ).fetchone()
    return bool(row["enabled"]) if row is not None else True


# ---------------------------------------------------------------------
# Quiet Mode — stored as one JSON settings value:
#   {"enabled": false, "schedule": [{"start": "21:00", "end": "08:00"}]}
# `schedule` entries may wrap past midnight (start > end).
# ---------------------------------------------------------------------

_QUIET_MODE_KEY = "quiet_mode"
_DEFAULT_QUIET_MODE = {"enabled": False, "schedule": []}


def get_quiet_mode(conn: sqlite3.Connection) -> dict:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (_QUIET_MODE_KEY,)).fetchone()
    if row is None or not row["value"]:
        return dict(_DEFAULT_QUIET_MODE)
    return json.loads(row["value"])


def set_quiet_mode(
    conn: sqlite3.Connection, enabled: bool | None = None, schedule: list[dict] | None = None
) -> dict:
    current = get_quiet_mode(conn)
    if enabled is not None:
        current["enabled"] = enabled
    if schedule is not None:
        current["schedule"] = schedule
    with conn:
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (_QUIET_MODE_KEY, json.dumps(current)),
        )
    return current


def _time_in_window(now: dt_time, start: dt_time, end: dt_time) -> bool:
    if start <= end:
        return start <= now <= end
    return now >= start or now <= end  # wraps past midnight


def is_quiet_mode_active(conn: sqlite3.Connection, now: datetime | None = None) -> bool:
    config = get_quiet_mode(conn)
    if config.get("enabled"):
        return True
    now = now or datetime.now()
    current_time = now.time()
    for window in config.get("schedule", []):
        try:
            start = dt_time.fromisoformat(window["start"])
            end = dt_time.fromisoformat(window["end"])
        except (KeyError, ValueError):
            continue
        if _time_in_window(current_time, start, end):
            return True
    return False


# ---------------------------------------------------------------------
# The feed itself
# ---------------------------------------------------------------------

def notify(
    conn: sqlite3.Connection,
    category: str,
    title: str,
    body: str | None = None,
    priority: str = "normal",
    media_id: int | None = None,
) -> dict | None:
    """Append a notification, unless its category is turned off.

    Quiet Mode deliberately does NOT suppress the row itself — Part 8's
    append-only philosophy applies to notifications too ("important
    information should never silently disappear"). What Quiet Mode
    controls is whether the UI surfaces a transient toast for it;
    :func:`is_quiet_mode_active` is what a caller checks before doing
    that. The row is always there afterwards either way.

    Returns ``None`` (and writes nothing) if the category is disabled.
    """
    _require_known_priority(priority)
    if not _category_enabled(conn, category):
        return None

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO notifications (category, priority, title, body, media_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (category, priority, title, body, media_id),
        )
    row = conn.execute("SELECT * FROM notifications WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def list_notifications(
    conn: sqlite3.Connection, unread_only: bool = False, limit: int = 50
) -> list[dict]:
    clause = "WHERE read_at IS NULL" if unread_only else ""
    rows = conn.execute(
        f"SELECT * FROM notifications {clause} ORDER BY created_at DESC, id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def count_unread(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COUNT(*) AS n FROM notifications WHERE read_at IS NULL").fetchone()
    return row["n"]


def mark_read(conn: sqlite3.Connection, notification_id: int) -> dict:
    with conn:
        conn.execute(
            "UPDATE notifications SET read_at = datetime('now') WHERE id = ? AND read_at IS NULL",
            (notification_id,),
        )
    row = conn.execute("SELECT * FROM notifications WHERE id = ?", (notification_id,)).fetchone()
    return dict(row)


def mark_all_read(conn: sqlite3.Connection) -> int:
    with conn:
        cursor = conn.execute("UPDATE notifications SET read_at = datetime('now') WHERE read_at IS NULL")
    return cursor.rowcount


# ---------------------------------------------------------------------
# Anniversaries (Part 8: ANNIVERSARIES) — computed on demand.
# There is no scheduler to push these on the actual day, so this is a
# query a caller (the Home view, on load) runs for "what happened
# around today's date in a previous year" rather than a push notification.
# ---------------------------------------------------------------------

_ANNIVERSARY_ACTIONS = {"added", "watched", "completed", "favorited", "rated"}


def list_anniversaries(
    conn: sqlite3.Connection, on_date: str | None = None, window_days: int = 3
) -> list[dict]:
    """History events that happened on/near this month+day in a past year."""
    target = datetime.fromisoformat(on_date) if on_date else datetime.now()
    rows = conn.execute(
        """
        SELECT history.id, history.media_id, history.action, history.created_at,
               media.title, media.media_type
        FROM history
        JOIN media ON media.id = history.media_id
        WHERE date(history.created_at) < date('now')
        ORDER BY history.created_at DESC
        """
    ).fetchall()

    hits = []
    for row in rows:
        if row["action"] not in _ANNIVERSARY_ACTIONS:
            continue
        happened = datetime.fromisoformat(row["created_at"].replace(" ", "T"))
        this_year_anniversary = happened.replace(year=target.year)
        delta_days = abs((this_year_anniversary.date() - target.date()).days)
        if delta_days <= window_days:
            years_ago = target.year - happened.year
            if years_ago > 0:
                hits.append({**dict(row), "years_ago": years_ago})
    return hits


def list_journal_memories(
    conn: sqlite3.Connection, on_date: str | None = None, window_days: int = 3
) -> list[dict]:
    """Journal entries written on/near this month+day in a past year —
    the same "on this day" shape as :func:`list_anniversaries`, but
    reading `journal_entries` instead of `history`. Falls back to
    `created_at` for entries with no explicit `entry_date` (Part 7:
    the entry is still dated by when it was written, even if the user
    never filled in what date it's *about*)."""
    target = datetime.fromisoformat(on_date) if on_date else datetime.now()
    rows = conn.execute(
        """
        SELECT journal_entries.id, journal_entries.media_id, journal_entries.title,
               journal_entries.content, journal_entries.mood,
               COALESCE(journal_entries.entry_date, journal_entries.created_at) AS effective_date,
               media.title AS media_title, media.media_type
        FROM journal_entries
        JOIN media ON media.id = journal_entries.media_id
        WHERE date(COALESCE(journal_entries.entry_date, journal_entries.created_at)) < date('now')
        ORDER BY effective_date DESC
        """
    ).fetchall()

    hits = []
    for row in rows:
        written = datetime.fromisoformat(row["effective_date"].replace(" ", "T"))
        this_year = written.replace(year=target.year)
        delta_days = abs((this_year.date() - target.date()).days)
        if delta_days <= window_days:
            years_ago = target.year - written.year
            if years_ago > 0:
                hits.append({**dict(row), "years_ago": years_ago})
    return hits
