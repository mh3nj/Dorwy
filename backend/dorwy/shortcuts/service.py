"""Keyboard shortcuts (Part 10: KEYBOARD SHORTCUTS, SHORTCUT MANAGER).

Only *overrides* live in the database — `shortcut_overrides`. An
action with no row here simply uses :data:`DEFAULT_SHORTCUTS`, so a
freshly-imported shortcut profile or a factory reset never has to
delete rows it doesn't know about, it just deletes everything.
"""

from __future__ import annotations

import json
import sqlite3

# Matches Part 10's own KEYBOARD SHORTCUTS list, plus the two documented
# Command Palette openers (UNIVERSAL COMMAND PALETTE: "Ctrl + Shift + P
# / Ctrl + K"). Combos use a simple "Ctrl+Shift+K" style string —
# parsing/matching that against real key events is the frontend's job
# (src/lib/shortcuts.ts), this module only stores and resolves conflicts.
DEFAULT_SHORTCUTS: dict[str, str] = {
    "open_command_palette": "Ctrl+K",
    "open_command_palette_alt": "Ctrl+Shift+P",
    "search": "Ctrl+F",
    "create_note": "Ctrl+N",
    "create_bookmark": "Ctrl+B",
    "toggle_pin": "Ctrl+P",
    "toggle_favorite": "Ctrl+D",
    "open_timeline": "Ctrl+T",
    "open_journal": "Ctrl+J",
    "open_history": "Ctrl+H",
    "open_collections": "Ctrl+E",
    "open_settings": "Ctrl+,",
    "switch_workspace": "Ctrl+Alt+W",
    "switch_theme": "Ctrl+Alt+T",
    "switch_library": "Ctrl+Alt+L",
    "import_folder": "Ctrl+I",
    "export": "Ctrl+Shift+E",
    "undo": "Ctrl+Z",
    "redo": "Ctrl+Shift+Z",
}


def get_shortcuts(conn: sqlite3.Connection) -> dict[str, str]:
    """Every known action mapped to its effective shortcut (override or default)."""
    merged = dict(DEFAULT_SHORTCUTS)
    rows = conn.execute("SELECT action_id, key_combo FROM shortcut_overrides").fetchall()
    merged.update({row["action_id"]: row["key_combo"] for row in rows})
    return merged


def set_shortcut(conn: sqlite3.Connection, action_id: str, key_combo: str) -> dict:
    key_combo = key_combo.strip()
    if not key_combo:
        raise ValueError("Shortcut cannot be empty")
    with conn:
        conn.execute(
            """
            INSERT INTO shortcut_overrides (action_id, key_combo, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(action_id) DO UPDATE SET
                key_combo = excluded.key_combo,
                updated_at = datetime('now')
            """,
            (action_id, key_combo),
        )
    return {"action_id": action_id, "key_combo": key_combo}


def reset_shortcut(conn: sqlite3.Connection, action_id: str) -> str | None:
    """Remove an override, reverting to the built-in default (or None
    if `action_id` isn't a known action at all)."""
    with conn:
        conn.execute("DELETE FROM shortcut_overrides WHERE action_id = ?", (action_id,))
    return DEFAULT_SHORTCUTS.get(action_id)


def reset_all_shortcuts(conn: sqlite3.Connection) -> dict[str, str]:
    with conn:
        conn.execute("DELETE FROM shortcut_overrides")
    return dict(DEFAULT_SHORTCUTS)


def detect_shortcut_conflicts(conn: sqlite3.Connection) -> list[dict]:
    """Group actions that currently share the same key combo.

    Returns one entry per conflicting combo: {"key_combo": ..., "action_ids": [...]}.
    Combos used by exactly one action aren't conflicts and are omitted.
    """
    effective = get_shortcuts(conn)
    by_combo: dict[str, list[str]] = {}
    for action_id, combo in effective.items():
        by_combo.setdefault(combo, []).append(action_id)
    return [
        {"key_combo": combo, "action_ids": sorted(action_ids)}
        for combo, action_ids in by_combo.items()
        if len(action_ids) > 1
    ]


def export_shortcuts(conn: sqlite3.Connection) -> str:
    """A portable shortcut profile — just the overrides, not the defaults,
    so importing it elsewhere still picks up that build's own defaults
    for anything the exporting user never touched."""
    rows = conn.execute("SELECT action_id, key_combo FROM shortcut_overrides").fetchall()
    return json.dumps({row["action_id"]: row["key_combo"] for row in rows})


def import_shortcuts(conn: sqlite3.Connection, profile_json: str) -> dict[str, str]:
    overrides = json.loads(profile_json)
    if not isinstance(overrides, dict):
        raise ValueError("Shortcut profile must be a JSON object of action_id -> key_combo")
    with conn:
        for action_id, key_combo in overrides.items():
            conn.execute(
                """
                INSERT INTO shortcut_overrides (action_id, key_combo, updated_at)
                VALUES (?, ?, datetime('now'))
                ON CONFLICT(action_id) DO UPDATE SET
                    key_combo = excluded.key_combo,
                    updated_at = datetime('now')
                """,
                (action_id, key_combo),
            )
    return get_shortcuts(conn)
