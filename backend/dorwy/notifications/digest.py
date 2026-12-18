"""Daily Digest (Part 8: NOTIFICATION CATEGORIES — "Daily Digest").

Corrects the scope note this build used to carry in
docs/ARCHITECTURE.md: pushing this on a schedule was never blocked by
a missing persistent process — `main.rs` already runs a 15-minute
polling thread for Part 9's scheduled automation rules, and this
module is meant to be called from that same thread (see
`run_daily_digest`'s own docstring for how it stays a once-a-day event
even though the thread wakes up every 15 minutes). What was genuinely
unbuilt was the content itself: deciding what "on this day" means for
a digest and composing it from what already exists —
`notifications.list_anniversaries` (history events) and
`notifications.list_journal_memories` (journal entries), both reused
here rather than duplicated.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from dorwy.notifications.service import list_anniversaries, list_journal_memories, notify
from dorwy.settings import service as settings_service

_LAST_RUN_KEY = "daily_digest_last_run_date"


def build_digest_content(conn: sqlite3.Connection, now: datetime | None = None) -> dict:
    """Pure computation, no side effects: what today's digest would
    contain. `run_daily_digest` builds on this; a future "preview
    today's digest" UI affordance can call it directly."""
    now = now or datetime.now()
    today = now.date().isoformat()
    return {
        "date": today,
        "anniversaries": list_anniversaries(conn, on_date=today, window_days=0),
        "journal_memories": list_journal_memories(conn, on_date=today, window_days=0),
    }


def _summarize(content: dict) -> str:
    parts = []
    anniversary_count = len(content["anniversaries"])
    memory_count = len(content["journal_memories"])
    if anniversary_count:
        noun = "anniversary" if anniversary_count == 1 else "anniversaries"
        parts.append(f"{anniversary_count} {noun}")
    if memory_count:
        noun = "journal memory" if memory_count == 1 else "journal memories"
        parts.append(f"{memory_count} {noun}")
    return " and ".join(parts) + " from today."


def run_daily_digest(
    conn: sqlite3.Connection, now: datetime | None = None, force: bool = False
) -> dict | None:
    """Compute today's digest and, if there's anything in it, notify.

    Called unconditionally from `main.rs`'s existing 15-minute polling
    thread alongside `run_due_scheduled_rules` — `force=False` there,
    so the once-a-day gate (`daily_digest_last_run_date`) is what
    keeps a person from getting the same digest 96 times a day rather
    than the thread's own interval. `force=True` is what the Settings
    view's manual "Check digest now" button passes: skips the
    already-ran-today gate (so trying it out doesn't mean waiting
    until tomorrow), but still respects `daily_digest_enabled` — same
    as `run_due_scheduled_rules`'s manual trigger still only runs
    rules that are themselves enabled, force here doesn't override the
    feature being off, only *when* it's allowed to run again.

    Returns `None` when skipped outright (disabled, or already run
    today and not forced); returns the built content either way
    otherwise, with `notified` telling the caller whether a
    notification was actually created (nothing to report still counts
    as a successful run — it just doesn't produce noise).
    """
    if settings_service.get_setting(conn, "daily_digest_enabled") != "true":
        return None

    now = now or datetime.now()
    today = now.date().isoformat()
    if not force and settings_service.get_setting(conn, _LAST_RUN_KEY) == today:
        return None

    content = build_digest_content(conn, now)
    settings_service.set_setting(conn, _LAST_RUN_KEY, today)

    total = len(content["anniversaries"]) + len(content["journal_memories"])
    notified = False
    if total > 0:
        notify(conn, "daily_digest", "Your daily digest", _summarize(content), priority="low")
        notified = True

    return {**content, "notified": notified}
