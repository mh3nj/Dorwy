"""Workspace Layouts (Part 10: COMMAND PALETTE & PRODUCTIVITY — "Recent
Workspaces", "Switch Workspace").

A workspace is a named, saved snapshot of the settings that are
genuinely *layout* state today: `sidebar_collapsed` and
`thumbnail_size`. See migration 0012's own comment for why the scope
stops there — `theme` and `default_sorting` remain plain global
settings rather than per-workspace ones, since they're the only two
fields anything in the frontend actually re-applies from `settings` on
load.

"Recent Workspaces" is deliberately not a new table: `switch_workspace`
below calls `command_palette.record_recent_item(conn, "workspace", ...)`,
reusing the same recency-tracking `recent_items` table every other
palette entry kind already uses (Part 10: SMART COMMANDS).
"""

from __future__ import annotations

import sqlite3

from dorwy.command_palette.service import record_recent_item
from dorwy.settings.service import set_setting


def create_workspace(
    conn: sqlite3.Connection,
    name: str,
    sidebar_collapsed: str,
    thumbnail_size: str,
) -> dict:
    """Save the given layout under `name`. Callers pass the *current*
    settings values explicitly (rather than this function reading them
    itself) so "save the layout I'm looking at right now" and "define
    a layout that isn't the active one" are both just this one call."""
    name = name.strip()
    if not name:
        raise ValueError("Workspace name cannot be empty")
    with conn:
        cursor = conn.execute(
            """
            INSERT INTO workspaces (name, sidebar_collapsed, thumbnail_size)
            VALUES (?, ?, ?)
            """,
            (name, sidebar_collapsed, thumbnail_size),
        )
    return get_workspace(conn, cursor.lastrowid)


def get_workspace(conn: sqlite3.Connection, workspace_id: int) -> dict:
    row = conn.execute("SELECT * FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
    if row is None:
        raise ValueError(f"No such workspace: {workspace_id}")
    return dict(row)


def list_workspaces(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM workspaces ORDER BY name COLLATE NOCASE ASC").fetchall()
    return [dict(row) for row in rows]


def rename_workspace(conn: sqlite3.Connection, workspace_id: int, new_name: str) -> dict:
    new_name = new_name.strip()
    if not new_name:
        raise ValueError("Workspace name cannot be empty")
    with conn:
        conn.execute(
            "UPDATE workspaces SET name = ?, updated_at = datetime('now') WHERE id = ?",
            (new_name, workspace_id),
        )
    return get_workspace(conn, workspace_id)


def update_workspace(
    conn: sqlite3.Connection,
    workspace_id: int,
    sidebar_collapsed: str | None = None,
    thumbnail_size: str | None = None,
) -> dict:
    """Overwrite the saved layout — e.g. "update this workspace to match
    how things look right now." Only the fields passed are touched."""
    current = get_workspace(conn, workspace_id)
    with conn:
        conn.execute(
            """
            UPDATE workspaces
            SET sidebar_collapsed = ?, thumbnail_size = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                sidebar_collapsed if sidebar_collapsed is not None else current["sidebar_collapsed"],
                thumbnail_size if thumbnail_size is not None else current["thumbnail_size"],
                workspace_id,
            ),
        )
    return get_workspace(conn, workspace_id)


def delete_workspace(conn: sqlite3.Connection, workspace_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))


def switch_workspace(conn: sqlite3.Connection, workspace_id: int) -> dict:
    """Apply a saved workspace's layout onto the live `settings` table
    (Part 10: "Switch Workspace") and record it as a recent item so
    "Recent Workspaces" has something real to show. Returns the
    workspace that was switched to, applied values included."""
    workspace = get_workspace(conn, workspace_id)
    set_setting(conn, "sidebar_collapsed", workspace["sidebar_collapsed"])
    set_setting(conn, "thumbnail_size", workspace["thumbnail_size"])
    record_recent_item(conn, "workspace", workspace_id, workspace["name"])
    return workspace
