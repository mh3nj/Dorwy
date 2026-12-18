-- Dorwy — Migration 0004: History & Memory Engine
-- Implements the remaining structural pieces of DORWY Part 8 (History
-- Engine, Snapshots, Notifications & Long-term Memory) that weren't
-- already covered:
--   * the append-only History Engine itself           -> `history` (0001)
--   * Watch / Listen / Learn sessions                  -> `watch_history` (0001)
--     (one generic session table serves all three: a lesson, a song
--     and a movie are all just `media` rows, per Part 3's own
--     philosophy — "Never duplicate shared information.")
--   * Revision history for notes/quotes/journal         -> 0003
-- Still missing before this migration: Snapshots and the Notification
-- System. Both are added here.
--
-- Explicitly NOT attempted, and not modelled here:
--   * "Overlay Mode" / lyric overlays during playback — Dorwy has no
--     window to draw an overlay on top of; playback is delegated
--     entirely to external players (Part 2: MEDIA STORAGE philosophy).
--     This is a real open design question, not an oversight.
--   * Smart Reminders / Daily Digest as *pushed*, scheduled
--     notifications — that needs a background scheduler, which is
--     Part 13 (Job System), not built yet. The data these would read
--     from (history, notes, ratings) already exists, so a scheduler
--     can be layered on top later without a schema change.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- Snapshots (Part 8: SNAPSHOTS, SNAPSHOT TYPES, COMPARE SNAPSHOTS).
-- "Snapshots preserve the complete state of a media page... Snapshots
-- never replace history. Snapshots simply preserve milestones."
-- `state_json` is a point-in-time capture assembled by
-- `snapshots/service.py` — rating, collections, tags, notes, journal
-- entries, bookmarks, favorite/pinned status, metadata, relationships,
-- and a timeline summary — never partial, always a full snapshot.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS snapshots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id        INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    snapshot_type   TEXT NOT NULL DEFAULT 'manual',   -- manual, automatic
    trigger         TEXT,                              -- completed, major_rating_change, finished_series, finished_course, library_migration, ...
    label           TEXT,                              -- optional user-given title, e.g. "2026"
    state_json      TEXT NOT NULL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (snapshot_type IN ('manual', 'automatic'))
);
CREATE INDEX IF NOT EXISTS idx_snapshots_media ON snapshots(media_id, created_at);

-- ---------------------------------------------------------------------
-- Notifications (Part 8: NOTIFICATION SYSTEM, NOTIFICATION DESIGN,
-- NOTIFICATION CATEGORIES, NOTIFICATION PRIORITY).
-- "Notifications should never interrupt the user... quietly appear
-- and disappear." This table is the in-app ambient feed; nothing here
-- steals focus or blocks anything by construction — it's just rows a
-- notification bell reads. Never deleted (Part 8's append-only
-- philosophy applies here too), only marked read.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS notifications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    category    TEXT NOT NULL,
    priority    TEXT NOT NULL DEFAULT 'normal',   -- low, normal, important, critical
    title       TEXT NOT NULL,
    body        TEXT,
    media_id    INTEGER REFERENCES media(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    read_at     TEXT,
    CHECK (priority IN ('low', 'normal', 'important', 'critical'))
);
CREATE INDEX IF NOT EXISTS idx_notifications_unread ON notifications(read_at) WHERE read_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_notifications_created ON notifications(created_at);

-- ---------------------------------------------------------------------
-- Notification preferences — one row per category (Part 8: "Users
-- choose exactly what appears... Everything individually
-- configurable."). A category with no row is treated as enabled by
-- default (see `notifications/service.py::DEFAULT_CATEGORIES`).
-- Quiet Mode itself lives in the existing `settings` key/value table
-- (key: "quiet_mode") rather than a new table — it's one small JSON
-- document (enabled flag + optional schedule), which is exactly what
-- `settings` is for.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS notification_preferences (
    category    TEXT PRIMARY KEY,
    enabled     INTEGER NOT NULL DEFAULT 1
);
