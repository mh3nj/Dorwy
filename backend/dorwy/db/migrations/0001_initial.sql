-- Dorwy — Migration 0001: Initial Schema
-- Implements the core entities described in DORWY Part 3
-- (Database Design, Data Model & Core Entities).
--
-- Design notes:
--   * Every kind of media (movie, series, season, episode, album, song,
--     course, lesson, audiobook, chapter, podcast, ...) is a row in the
--     single `media` table. Hierarchy (Series -> Season -> Episode, etc.)
--     is expressed with `parent_media_id`, per "Every one of them is
--     fundamentally a Media Item" (Part 3).
--   * Ratings, watch history and search are append-only / derived — see
--     the PERSONAL RATINGS, WATCH HISTORY and HISTORY sections of Part 3.
--   * Files are only ever referenced, never owned — see MEDIA STORAGE
--     in Part 2 and Part 3.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- Franchises (a movie "may belong to a Franchise")
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS franchises (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    description TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------------
-- Media — the core entity. Movies, Series, Seasons, Episodes, Anime,
-- Animation, Documentaries, Courses, Lessons, Music, Albums, Songs,
-- Audiobooks, Chapters, Podcasts, Episodes, Concerts, Lectures, etc.
-- all live here. media_type + parent_media_id describe what a row is
-- and where it sits in its hierarchy.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS media (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_media_id  INTEGER REFERENCES media(id) ON DELETE CASCADE,
    media_type       TEXT NOT NULL,
    title            TEXT NOT NULL,
    original_title   TEXT,
    sort_title       TEXT,
    description      TEXT,
    release_date     TEXT,               -- ISO-8601 date
    runtime_seconds  INTEGER,
    language         TEXT,
    country          TEXT,
    sort_order       INTEGER NOT NULL DEFAULT 0,   -- episode/track/lesson order within parent
    favorite         INTEGER NOT NULL DEFAULT 0,   -- boolean
    pinned           INTEGER NOT NULL DEFAULT 0,
    archived         INTEGER NOT NULL DEFAULT 0,
    hidden           INTEGER NOT NULL DEFAULT 0,
    completed        INTEGER NOT NULL DEFAULT 0,
    current_rating   REAL,                -- cached snapshot of latest overall rating (history lives in `ratings`)
    poster_path      TEXT,
    backdrop_path    TEXT,
    franchise_id     INTEGER REFERENCES franchises(id) ON DELETE SET NULL,
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at       TEXT NOT NULL DEFAULT (datetime('now')),
    imported_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_media_type      ON media(media_type);
CREATE INDEX IF NOT EXISTS idx_media_parent    ON media(parent_media_id);
CREATE INDEX IF NOT EXISTS idx_media_sort_title ON media(sort_title);
CREATE INDEX IF NOT EXISTS idx_media_favorite  ON media(favorite) WHERE favorite = 1;
CREATE INDEX IF NOT EXISTS idx_media_pinned    ON media(pinned) WHERE pinned = 1;

-- ---------------------------------------------------------------------
-- Media files — references only. Dorwy never copies, moves, renames or
-- deletes user files (Part 2: MEDIA STORAGE).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS media_files (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id       INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    absolute_path  TEXT NOT NULL UNIQUE,
    relative_path  TEXT,
    file_size      INTEGER,
    last_modified  TEXT,
    checksum       TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_media_files_media ON media_files(media_id);

-- ---------------------------------------------------------------------
-- Collections — virtual folders. Never move or duplicate files.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS collections (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_collection_id INTEGER REFERENCES collections(id) ON DELETE SET NULL,
    name                 TEXT NOT NULL,
    description          TEXT,
    cover_path           TEXT,
    banner_path          TEXT,
    color                TEXT,
    icon                 TEXT,
    pinned               INTEGER NOT NULL DEFAULT 0,
    sort_order           INTEGER NOT NULL DEFAULT 0,
    created_at           TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at           TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS media_collections (
    media_id      INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    sort_order    INTEGER NOT NULL DEFAULT 0,
    added_at      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (media_id, collection_id)
);

-- ---------------------------------------------------------------------
-- Tags — unlimited, many-to-many, user tags behave like built-ins.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tags (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS media_tags (
    media_id INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    tag_id   INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (media_id, tag_id)
);

-- ---------------------------------------------------------------------
-- People (actors, directors, artists, authors, narrators, composers...)
-- and genres — needed for the search index and relationships described
-- in Part 3.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS people (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    photo_path TEXT
);

CREATE TABLE IF NOT EXISTS media_people (
    media_id       INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    person_id      INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    role           TEXT NOT NULL,   -- actor, director, artist, author, narrator, composer, ...
    character_name TEXT,
    sort_order     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (media_id, person_id, role)
);

CREATE TABLE IF NOT EXISTS genres (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS media_genres (
    media_id INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    genre_id INTEGER NOT NULL REFERENCES genres(id) ON DELETE CASCADE,
    PRIMARY KEY (media_id, genre_id)
);

-- ---------------------------------------------------------------------
-- Notes — first-class objects, threaded replies up to 3 levels deep.
-- Depth is enforced in the service layer (backend/dorwy/notes/service.py)
-- as well as here for defence in depth.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS notes (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id          INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    parent_note_id    INTEGER REFERENCES notes(id) ON DELETE CASCADE,
    depth             INTEGER NOT NULL DEFAULT 0,  -- 0, 1 or 2 (three levels total)
    timestamp_seconds INTEGER,                      -- optional: moment in the media this refers to
    markdown_content  TEXT NOT NULL,
    pinned            INTEGER NOT NULL DEFAULT 0,
    favorite          INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (depth BETWEEN 0 AND 2)
);
CREATE INDEX IF NOT EXISTS idx_notes_media  ON notes(media_id);
CREATE INDEX IF NOT EXISTS idx_notes_parent ON notes(parent_note_id);

-- ---------------------------------------------------------------------
-- Timeline events — bookmarks, favorite scenes, screenshots, quotes,
-- comments, milestones. Independent records, always chronological.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS timeline_events (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id          INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    event_type        TEXT NOT NULL,  -- bookmark, favorite_scene, screenshot, quote, comment, milestone
    timestamp_seconds INTEGER,
    icon              TEXT,
    note_id           INTEGER REFERENCES notes(id) ON DELETE SET NULL,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_timeline_media_time ON timeline_events(media_id, timestamp_seconds);

-- ---------------------------------------------------------------------
-- Bookmarks — separate entities, many per media. One may be flagged as
-- the "Continue Watching / Listening / Learning" marker.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bookmarks (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id            INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    timestamp_seconds   INTEGER NOT NULL,
    name                TEXT,
    color               TEXT,
    note                TEXT,
    is_continue_marker  INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    last_accessed_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_bookmarks_media ON bookmarks(media_id);
CREATE INDEX IF NOT EXISTS idx_bookmarks_continue ON bookmarks(media_id) WHERE is_continue_marker = 1;

-- ---------------------------------------------------------------------
-- Watch / listen history — append-only, one row per session, never
-- overwritten (Part 3: WATCH HISTORY).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS watch_history (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id              INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    started_at            TEXT NOT NULL,
    finished_at           TEXT,
    completion_percentage REAL,
    player_used           TEXT,
    created_at            TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_watch_history_media ON watch_history(media_id);

-- ---------------------------------------------------------------------
-- Ratings — append-only history. `media.current_rating` is a cached
-- snapshot of the latest `overall` value for fast sort/filter.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ratings (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id           INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    overall            REAL,
    story              REAL,
    characters         REAL,
    music              REAL,
    visuals            REAL,
    animation          REAL,
    voice_acting       REAL,
    comedy             REAL,
    pacing             REAL,
    ending             REAL,
    rewatch_value      REAL,
    originality        REAL,
    emotional_impact   REAL,
    technical_quality  REAL,
    comment            TEXT,
    rated_at           TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_ratings_media ON ratings(media_id, rated_at);

-- ---------------------------------------------------------------------
-- Attachments — images, markdown, PDF, text, subtitles, lyrics, other.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS attachments (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id         INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    path             TEXT NOT NULL,
    name             TEXT NOT NULL,
    attachment_type  TEXT NOT NULL,  -- image, markdown, pdf, text, subtitle, lyrics, other
    size_bytes       INTEGER,
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_attachments_media ON attachments(media_id);

-- ---------------------------------------------------------------------
-- Lyrics — plain and synced, per song, language-ready.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lyrics (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id   INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    format     TEXT NOT NULL,  -- plain, synced
    language   TEXT,
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_lyrics_media ON lyrics(media_id);

-- ---------------------------------------------------------------------
-- History — append-only audit trail of important user actions.
-- Never silently deleted (Part 3: HISTORY).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id     INTEGER REFERENCES media(id) ON DELETE CASCADE,
    action       TEXT NOT NULL,  -- added, watched, completed, rated, commented, bookmarked, pinned, favorited, updated_metadata, changed_collection
    details_json TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_history_media   ON history(media_id);
CREATE INDEX IF NOT EXISTS idx_history_created ON history(created_at);

-- ---------------------------------------------------------------------
-- Settings — application-level key/value store. Belongs to the app,
-- not to media (Part 3: SETTINGS).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

-- ---------------------------------------------------------------------
-- Themes — packaged, never hardcoded (Part 3: THEMES).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS themes (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT NOT NULL UNIQUE,
    is_builtin       INTEGER NOT NULL DEFAULT 0,
    definition_json  TEXT NOT NULL,
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------------
-- Search index — FTS5 across everything searchable (Part 2 + Part 4).
-- Kept in sync with triggers on the tables that feed it.
-- ---------------------------------------------------------------------
CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(
    media_id UNINDEXED,
    source_type UNINDEXED,   -- title, description, note, lyrics, tag, collection, person, genre
    content
);

CREATE TRIGGER IF NOT EXISTS trg_media_ai AFTER INSERT ON media BEGIN
    INSERT INTO search_index (media_id, source_type, content)
    VALUES (NEW.id, 'title', NEW.title || ' ' || COALESCE(NEW.original_title, '') || ' ' || COALESCE(NEW.description, ''));
END;

CREATE TRIGGER IF NOT EXISTS trg_media_au AFTER UPDATE ON media BEGIN
    DELETE FROM search_index WHERE media_id = OLD.id AND source_type = 'title';
    INSERT INTO search_index (media_id, source_type, content)
    VALUES (NEW.id, 'title', NEW.title || ' ' || COALESCE(NEW.original_title, '') || ' ' || COALESCE(NEW.description, ''));
END;

CREATE TRIGGER IF NOT EXISTS trg_media_ad AFTER DELETE ON media BEGIN
    DELETE FROM search_index WHERE media_id = OLD.id;
END;

CREATE TRIGGER IF NOT EXISTS trg_notes_ai AFTER INSERT ON notes BEGIN
    INSERT INTO search_index (media_id, source_type, content)
    VALUES (NEW.media_id, 'note', NEW.markdown_content);
END;

CREATE TRIGGER IF NOT EXISTS trg_notes_au AFTER UPDATE ON notes BEGIN
    DELETE FROM search_index WHERE media_id = OLD.media_id AND source_type = 'note' AND content = OLD.markdown_content;
    INSERT INTO search_index (media_id, source_type, content)
    VALUES (NEW.media_id, 'note', NEW.markdown_content);
END;
