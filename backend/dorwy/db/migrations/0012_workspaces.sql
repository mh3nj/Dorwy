-- Dorwy — Migration 0012: Workspace Layouts
-- Fills the one gap Part 10 (COMMAND PALETTE & PRODUCTIVITY), Part 12
-- (JOB SYSTEM's Power Awareness scope note) and Part 16 (WORKSPACE
-- VALIDATION) all separately flagged as "no `workspaces` table exists
-- yet" — see migration 0006's own note and docs/ARCHITECTURE.md.
--
-- Scope decision, made honestly narrow rather than guessed wide: a
-- workspace captures the settings that are genuinely *layout* state —
-- `sidebar_collapsed` and `thumbnail_size` — not every key in the
-- `settings` table. `theme` and `default_sorting` stay global
-- preferences, not per-workspace, because today only
-- `sidebar_collapsed` is actually live-applied anywhere in the
-- frontend on load; extending "switch workspace" to fields nothing
-- currently re-applies would be a UI promise this build can't keep.
-- "Recent Workspaces" (Part 10: SMART COMMANDS) deliberately reuses
-- the existing `recent_items` table from migration 0006
-- (`item_type = 'workspace'`) rather than tracking a second, parallel
-- history — see `command_palette/service.py::record_recent_item`.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS workspaces (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    name              TEXT NOT NULL UNIQUE,
    sidebar_collapsed TEXT NOT NULL DEFAULT 'false',
    thumbnail_size    TEXT NOT NULL DEFAULT 'medium',
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
