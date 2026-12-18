"""Command palette persistence (Part 10: COMMAND ALIASES, COMMAND
FAVORITES, SMART COMMANDS, RECENT ITEMS).

The palette's built-in command list — "Open Media", "Create Note",
"Switch Theme", and so on — is static and lives in the frontend
(`src/lib/commands.ts`), since it never changes at runtime and every
entry just composes an existing Tauri command. What this module
persists is everything that's genuinely per-user and changes with use:
aliases someone typed in, commands they starred, how often/recently
each command ran, and the trail of recently-opened items the palette
surfaces first (SMART COMMANDS: "Recently used... Frequently used...
Recent media... Recent searches").

Commands are identified by a plain string `command_id` throughout
(e.g. `"create_note"`, `"open_settings"`) — this module never
validates that a given id is a real command, because the frontend's
static registry is the only thing that knows the full set, and a
future built-in command should never need a migration to become
alias-able or favoritable.
"""

from __future__ import annotations

import sqlite3

# ---------------------------------------------------------------------
# Aliases
# ---------------------------------------------------------------------

def add_command_alias(conn: sqlite3.Connection, alias: str, command_id: str) -> dict:
    alias = alias.strip().lower()
    if not alias:
        raise ValueError("Alias cannot be empty")
    with conn:
        conn.execute(
            """
            INSERT INTO command_aliases (alias, command_id) VALUES (?, ?)
            ON CONFLICT(alias) DO UPDATE SET command_id = excluded.command_id
            """,
            (alias, command_id),
        )
    row = conn.execute("SELECT * FROM command_aliases WHERE alias = ?", (alias,)).fetchone()
    return dict(row)


def remove_command_alias(conn: sqlite3.Connection, alias: str) -> None:
    with conn:
        conn.execute("DELETE FROM command_aliases WHERE alias = ?", (alias.strip().lower(),))


def list_command_aliases(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM command_aliases ORDER BY alias ASC").fetchall()
    return [dict(row) for row in rows]


def resolve_command_alias(conn: sqlite3.Connection, alias: str) -> str | None:
    """Return the command_id an alias points to, or None if it isn't one."""
    row = conn.execute(
        "SELECT command_id FROM command_aliases WHERE alias = ?", (alias.strip().lower(),)
    ).fetchone()
    return row["command_id"] if row else None


# ---------------------------------------------------------------------
# Favorites
# ---------------------------------------------------------------------

def favorite_command(conn: sqlite3.Connection, command_id: str) -> None:
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO command_favorites (command_id) VALUES (?)", (command_id,)
        )


def unfavorite_command(conn: sqlite3.Connection, command_id: str) -> None:
    with conn:
        conn.execute("DELETE FROM command_favorites WHERE command_id = ?", (command_id,))


def list_favorite_commands(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT command_id FROM command_favorites ORDER BY favorited_at DESC"
    ).fetchall()
    return [row["command_id"] for row in rows]


# ---------------------------------------------------------------------
# Usage (recently used + frequently used)
# ---------------------------------------------------------------------

def record_command_execution(conn: sqlite3.Connection, command_id: str) -> dict:
    with conn:
        conn.execute(
            """
            INSERT INTO command_usage (command_id, use_count, last_used_at)
            VALUES (?, 1, strftime('%Y-%m-%d %H:%M:%f', 'now'))
            ON CONFLICT(command_id) DO UPDATE SET
                use_count = use_count + 1,
                last_used_at = strftime('%Y-%m-%d %H:%M:%f', 'now')
            """,
            (command_id,),
        )
    row = conn.execute("SELECT * FROM command_usage WHERE command_id = ?", (command_id,)).fetchone()
    return dict(row)


def list_recent_commands(conn: sqlite3.Connection, limit: int = 10) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM command_usage ORDER BY last_used_at DESC, command_id ASC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(row) for row in rows]


def list_frequent_commands(conn: sqlite3.Connection, limit: int = 10) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM command_usage ORDER BY use_count DESC, last_used_at DESC, command_id ASC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------
# Recent items
# ---------------------------------------------------------------------

def record_recent_item(
    conn: sqlite3.Connection, item_type: str, item_id: str, item_label: str | None = None
) -> None:
    with conn:
        # One entry per (type, id): re-accessing something moves it back
        # to the top rather than piling up duplicate rows.
        conn.execute(
            "DELETE FROM recent_items WHERE item_type = ? AND item_id = ?",
            (item_type, str(item_id)),
        )
        conn.execute(
            """
            INSERT INTO recent_items (item_type, item_id, item_label, accessed_at)
            VALUES (?, ?, ?, datetime('now'))
            """,
            (item_type, str(item_id), item_label),
        )


def list_recent_items(conn: sqlite3.Connection, item_type: str | None = None, limit: int = 10) -> list[dict]:
    # Ordered by id as well as accessed_at: each (re)access is a fresh
    # delete+insert (see record_recent_item above), so a higher id always
    # means "happened more recently" even when two accesses land in the
    # same wall-clock second.
    if item_type is not None:
        rows = conn.execute(
            """
            SELECT * FROM recent_items WHERE item_type = ?
            ORDER BY accessed_at DESC, id DESC LIMIT ?
            """,
            (item_type, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM recent_items ORDER BY accessed_at DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]
