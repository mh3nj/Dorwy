"""Application settings — belongs to the app, not to media (Part 3: SETTINGS).

A plain key/value table is enough: window layout, theme, language,
preferred external player, thumbnail size, default sorting all fit the
same shape, and new settings never require a schema change.
"""

from __future__ import annotations

import sqlite3

DEFAULTS = {
    "theme": "dorwy-light",
    "language": "en",
    "preferred_external_player": "",
    "thumbnail_size": "medium",
    "default_sorting": "sort_title",
    "sidebar_collapsed": "false",
    # Part 8: NOTIFICATION CATEGORIES — "Daily Digest." Opt-out, like
    # every other notification category (`get_preferences` defaults
    # everything to enabled) — this one just also needs a schedule,
    # not only a toggle, hence the separate `daily_digest_last_run_date`
    # key `notifications/digest.py` reads/writes to stay a once-a-day
    # event. See that module's docstring for why this was a content
    # gap, not an infrastructure one.
    "daily_digest_enabled": "true",
    "daily_digest_last_run_date": "",
    # Part 16: SAFE MODE. A plain setting, not its own table — same
    # reasoning as every other setting here: one flag, checked by
    # whichever systems it's meant to quiet (see
    # `is_safe_mode_active`'s own docstring for exactly which).
    "safe_mode_enabled": "false",
    # Part 17: VERSION HISTORY — "Configuration Version." A version
    # number for the *shape* of `DEFAULTS`/settings itself, not any one
    # setting's value — bumped whenever a future release changes what
    # keys exist or what they mean, so `migration.get_version_info` has
    # something real to report instead of guessing from a setting's
    # current value.
    "configuration_version": "1",
}


def get_setting(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is not None:
        return row["value"]
    return DEFAULTS.get(key, default)


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    with conn:
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )


def all_settings(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    merged = dict(DEFAULTS)
    merged.update({row["key"]: row["value"] for row in rows})
    return merged


def is_safe_mode_active(conn: sqlite3.Connection) -> bool:
    """Part 16: SAFE MODE — "Disable: Plugins, Automation, Custom
    Themes, Custom Workspaces, Background Jobs, Optional Extensions.
    Use default application settings. Never modify user data
    automatically."

    This flag is read directly by the systems it's meant to quiet
    rather than Safe Mode reaching into them: `automation/service.py`'s
    `dispatch_event` and `plugins/service.py`'s `dispatch_plugin_event`
    both check it and no-op when active (so an already-enabled rule or
    plugin goes inert without anyone having to disable each one by
    hand), and `jobs/service.py`'s `create_job` refuses to queue new
    background work. Recovery Center tools deliberately bypass all of
    this — they call the underlying functions directly (`clear_cache`,
    `run_integrity_check`, ...) rather than going through the job queue
    or dispatch, exactly so they keep working *while* Safe Mode is
    active; that's the whole reason Safe Mode opens into the Recovery
    Center rather than leaving the user stuck. "Never modify user data
    automatically" already describes the rest of this codebase's
    default behavior (nothing here runs unattended except automation
    rules and plugin event handlers, which is precisely what this flag
    turns off) — there's nothing further Safe Mode needs to suppress.
    """
    return get_setting(conn, "safe_mode_enabled") == "true"


def enable_safe_mode(conn: sqlite3.Connection) -> dict:
    set_setting(conn, "safe_mode_enabled", "true")
    return {"safe_mode_enabled": True}


def disable_safe_mode(conn: sqlite3.Connection) -> dict:
    set_setting(conn, "safe_mode_enabled", "false")
    return {"safe_mode_enabled": False}


def reset_configuration(conn: sqlite3.Connection) -> dict:
    """Part 16: RECOVERY TOOLS — "Reset Configuration." Every setting
    reverts to `DEFAULTS` (deleting the overrides is enough — every
    reader already falls back to `DEFAULTS` for a missing key)."""
    with conn:
        count = conn.execute("SELECT COUNT(*) AS n FROM settings").fetchone()["n"]
        conn.execute("DELETE FROM settings")
    return {"settings_reset": count}


def reset_theme(conn: sqlite3.Connection) -> dict:
    """Part 16: RECOVERY TOOLS — "Reset Theme." Narrower than
    `reset_configuration`: only the theme setting, everything else the
    user has configured stays put."""
    set_setting(conn, "theme", DEFAULTS["theme"])
    return {"theme": DEFAULTS["theme"]}
