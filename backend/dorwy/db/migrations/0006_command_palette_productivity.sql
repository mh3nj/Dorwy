-- Dorwy — Migration 0006: Command Palette & Productivity
-- Implements the persisted half of DORWY Part 10 (Command Palette,
-- Quick Actions, Shortcuts & Productivity). The command palette's
-- *built-in* command list (Open Media, Create Note, Switch Theme, ...)
-- is static data that lives in the frontend (src/lib/commands.ts) —
-- nothing to persist there. What genuinely needs a database is the
-- part that's per-user and changes over time: aliases, favorites,
-- usage-driven ranking, recent items, custom shortcuts, and the
-- session undo/redo stack.
--
-- What Part 10 explicitly asks for that this migration does NOT model:
--   * Workspace Layouts — no `workspaces` table exists in this build
--     (same gap noted in migration 0005); "recent workspaces" and
--     "switch workspace" are therefore not tracked here.
--   * Drag & Drop, multi-selection itself, and Productivity Mode are
--     pure frontend/UI concerns with nothing to persist.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- Command aliases — "'fav' means Favorite Current Media" (COMMAND ALIASES)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS command_aliases (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    alias      TEXT NOT NULL UNIQUE,
    command_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------------
-- Command favorites — "Favorite commands appear first." (COMMAND FAVORITES)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS command_favorites (
    command_id   TEXT PRIMARY KEY,
    favorited_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now'))
);

-- ---------------------------------------------------------------------
-- Command usage — backs both "recently used" and "frequently used"
-- (SMART COMMANDS, COMMAND HISTORY: "Allow repeating previous commands
-- quickly."). `last_used_at` uses millisecond precision (rather than
-- the `datetime('now')` used elsewhere in this schema) because this is
-- the one timestamp in the app two writes can plausibly land on the
-- exact same second: repeatedly running the same command from the
-- palette. A stable id can't substitute the way it does elsewhere
-- (e.g. `history`) — repeated use UPDATEs the same row in place rather
-- than inserting a new one, so there's no fresh id to sort by.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS command_usage (
    command_id   TEXT PRIMARY KEY,
    use_count    INTEGER NOT NULL DEFAULT 0,
    last_used_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now'))
);

-- ---------------------------------------------------------------------
-- Recent items — "Recent Media / Collections / Notes / Libraries /
-- Workspaces / Themes / Searches... Allow quick reopening." (RECENT ITEMS)
-- One table, discriminated by item_type, so a new recent-item kind
-- never needs a schema change. item_id is TEXT so it can hold either a
-- numeric row id (as a string) or a search string.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS recent_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    item_type   TEXT NOT NULL,   -- media, collection, note, journal_entry, theme, search_query
    item_id     TEXT NOT NULL,
    item_label  TEXT,             -- denormalized display text at the time it was accessed
    accessed_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_recent_items_type_time ON recent_items(item_type, accessed_at DESC);

-- ---------------------------------------------------------------------
-- Shortcuts — only overrides are stored; anything with no row here
-- still has the built-in default (see shortcuts/service.py's
-- DEFAULT_SHORTCUTS). "Users should: View / Search / Edit / Reset
-- shortcuts... Detect conflicts automatically." (SHORTCUT MANAGER)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS shortcut_overrides (
    action_id  TEXT PRIMARY KEY,
    key_combo  TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------------
-- Undo / redo — "Support Undo and Redo throughout the application
-- whenever practical... Undo history should survive accidental
-- mistakes during the current session." (UNDO & REDO)
--
-- Modeled as one append-only log with a two-state flag rather than two
-- separate stacks: `state = 'active'` rows are undoable, `state =
-- 'undone'` rows are redoable. Recording a brand new undoable action
-- always deletes every `undone` row first (a fresh action invalidates
-- whatever redo history existed, same as any conventional undo stack),
-- so `undone` rows are always exactly the current redo stack, most
-- recent last.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS undo_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    action_type  TEXT NOT NULL,   -- media_field_toggle, media_tag, media_collection
    description  TEXT NOT NULL,   -- human-readable, e.g. "Favorited 'The Matrix'"
    payload_json TEXT NOT NULL,
    state        TEXT NOT NULL DEFAULT 'active',  -- active, undone
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (state IN ('active', 'undone'))
);
CREATE INDEX IF NOT EXISTS idx_undo_log_state ON undo_log(state, id);
