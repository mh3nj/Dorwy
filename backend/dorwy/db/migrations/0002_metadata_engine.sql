-- Dorwy — Migration 0002: Metadata Engine
-- Implements the structural pieces of DORWY Part 6 (Metadata Engine,
-- Import System & Artwork Management) that Migration 0001 didn't yet
-- cover: per-field confidence/ownership/locking, metadata version
-- history, galleries, import run reports, and missing-file tracking.
--
-- Central philosophy carried over from Part 6: "The user is always the
-- final authority... Never overwrite user edits automatically."

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- Field metadata — confidence, ownership and lock state for individual
-- editable fields on a media item (Part 6: METADATA CONFIDENCE SYSTEM,
-- FIELD OWNERSHIP, LOCKED FIELDS). One row per (media_id, field_name);
-- a field with no row here has never been touched by anything.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS field_metadata (
    media_id    INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    field_name  TEXT NOT NULL,
    confidence  TEXT NOT NULL DEFAULT 'missing',   -- verified, imported, guessed, missing
    owner       TEXT NOT NULL DEFAULT 'importer',  -- user, importer, metadata_source, migration, plugin
    locked      INTEGER NOT NULL DEFAULT 0,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (media_id, field_name)
);

-- ---------------------------------------------------------------------
-- Metadata history — append-only, never overwritten (Part 6: VERSION
-- HISTORY: "Users should always know why something changed.")
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS metadata_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id        INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    field_name      TEXT NOT NULL,
    previous_value  TEXT,
    new_value       TEXT,
    source          TEXT NOT NULL,   -- user, importer, metadata_source, migration, plugin
    reason          TEXT,
    changed_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_metadata_history_media ON metadata_history(media_id, field_name);

-- ---------------------------------------------------------------------
-- Media artwork — several images per slot (poster, backdrop, logo,
-- artist image, album cover), one marked favorite per (media, type)
-- (Part 6: ARTWORK ENGINE + MULTIPLE ARTWORKS: "Poster 1, Poster 2,
-- Poster 3, Favorite Poster... Users choose which one is active.").
-- `media.poster_path` / `media.backdrop_path` are kept as a cached
-- pointer to whichever row here is currently favorite, the same
-- pattern `media.current_rating` uses for the ratings table.
-- Collection cover/banner artwork already has dedicated columns on
-- `collections` (migration 0001) and isn't duplicated here.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS media_artwork (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id      INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    artwork_type  TEXT NOT NULL,   -- poster, backdrop, logo, artist_image, album_cover
    path          TEXT NOT NULL,
    is_favorite   INTEGER NOT NULL DEFAULT 0,
    source        TEXT NOT NULL DEFAULT 'user',  -- user, importer, metadata_source
    added_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_media_artwork_media_type ON media_artwork(media_id, artwork_type);

-- ---------------------------------------------------------------------
-- Gallery images — distinct from the single poster/backdrop slot
-- (Part 6: GALLERY).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gallery_images (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id    INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    path        TEXT NOT NULL,
    caption     TEXT,
    note        TEXT,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    added_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_gallery_media ON gallery_images(media_id);

-- ---------------------------------------------------------------------
-- Import run reports (Part 6: IMPORT LOG — "Every import creates a
-- report.")
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS import_runs (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    source_path                 TEXT NOT NULL,
    media_type_hint              TEXT NOT NULL,
    started_at                  TEXT NOT NULL,
    finished_at                 TEXT,
    scanned_count                INTEGER NOT NULL DEFAULT 0,
    added_count                  INTEGER NOT NULL DEFAULT 0,
    skipped_existing_count       INTEGER NOT NULL DEFAULT 0,
    skipped_unsupported_count    INTEGER NOT NULL DEFAULT 0,
    unknown_count                 INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_import_runs_started ON import_runs(started_at);

-- ---------------------------------------------------------------------
-- Missing-file tracking (Part 6: RECOVERY + VERIFICATION SCAN). NULL
-- means the file was present the last time anything checked.
-- ---------------------------------------------------------------------
ALTER TABLE media_files ADD COLUMN missing_since TEXT;
