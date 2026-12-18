-- Dorwy — Migration 0003: Knowledge Engine
-- Implements DORWY Part 7 (Knowledge Engine, Journal, Timeline, Notes
-- & Personal Memory) beyond what Migration 0001 already covered
-- (notes, timeline, bookmarks, ratings).
--
-- Central line from the spec: "Media changes very little. People
-- change constantly. Dorwy should preserve the relationship between
-- the user and the media." Every table here exists to keep something
-- from silently disappearing.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- Note revisions (Part 7: EDIT HISTORY — "Editing a note should never
-- silently overwrite. Store revision history."). One row per PREVIOUS
-- version, written right before an edit replaces it — the current
-- text always lives on `notes.markdown_content` itself, same as
-- `field_metadata` vs. `media` in the metadata engine.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS note_revisions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id           INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    markdown_content  TEXT NOT NULL,
    edited_at         TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_note_revisions_note ON note_revisions(note_id);

-- ---------------------------------------------------------------------
-- Journal entries (Part 7: JOURNAL MODE — "one of Dorwy's signature
-- features... entries are NOT tied to timestamps. They describe
-- memories, thoughts, experiences, growth."). `entry_type`
-- distinguishes a Journal entry from a Memory (Part 7: MEMORIES) —
-- the two sections describe the same shape of data (free text tied to
-- a media item, no timestamp requirement, optional context), so they
-- share a table rather than duplicating one for a label difference.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS journal_entries (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id         INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    entry_type       TEXT NOT NULL DEFAULT 'journal',  -- journal, memory
    title            TEXT,
    entry_date       TEXT,      -- the date the entry itself refers to, not necessarily "now"
    content          TEXT NOT NULL,
    mood             TEXT,
    rating_snapshot  REAL,      -- what the user's rating was AT THE TIME of this entry, if noted
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_journal_media ON journal_entries(media_id, entry_type);

CREATE TABLE IF NOT EXISTS journal_entry_revisions (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    journal_entry_id   INTEGER NOT NULL REFERENCES journal_entries(id) ON DELETE CASCADE,
    content            TEXT NOT NULL,
    edited_at          TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_journal_revisions_entry ON journal_entry_revisions(journal_entry_id);

CREATE TABLE IF NOT EXISTS journal_entry_tags (
    journal_entry_id  INTEGER NOT NULL REFERENCES journal_entries(id) ON DELETE CASCADE,
    tag_id            INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (journal_entry_id, tag_id)
);

-- ---------------------------------------------------------------------
-- Quotes (Part 7: QUOTES — "Quotes deserve their own entity.").
-- Revision history applies here too (Part 7: REVISION HISTORY lists
-- Quotes explicitly alongside Notes and Journal Entries).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS quotes (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id           INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    quote_text         TEXT NOT NULL,
    timestamp_seconds  INTEGER,
    speaker            TEXT,
    context            TEXT,
    personal_thoughts  TEXT,
    favorite           INTEGER NOT NULL DEFAULT 0,
    created_at         TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at         TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_quotes_media ON quotes(media_id);

CREATE TABLE IF NOT EXISTS quote_revisions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    quote_id    INTEGER NOT NULL REFERENCES quotes(id) ON DELETE CASCADE,
    quote_text  TEXT NOT NULL,
    edited_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_quote_revisions_quote ON quote_revisions(quote_id);

-- ---------------------------------------------------------------------
-- Favorite scenes (Part 7: FAVORITE SCENES — "not bookmarks... they
-- represent memorable moments.").
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS favorite_scenes (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id           INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    timestamp_seconds  INTEGER,
    scene_name         TEXT,
    screenshot_path    TEXT,
    reason             TEXT,
    personal_notes     TEXT,
    created_at         TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_favorite_scenes_media ON favorite_scenes(media_id);

-- ---------------------------------------------------------------------
-- Screenshots (Part 7: SCREENSHOTS — timestamp, caption, favorite,
-- gallery position). Rather than a near-duplicate of `gallery_images`
-- (migration 0002) for a caption/timestamp/favorite difference, a
-- screenshot IS a gallery image with those fields filled in — so the
-- table gains the two columns Part 6's plain Gallery didn't need.
-- ---------------------------------------------------------------------
ALTER TABLE gallery_images ADD COLUMN timestamp_seconds INTEGER;
ALTER TABLE gallery_images ADD COLUMN favorite INTEGER NOT NULL DEFAULT 0;

-- ---------------------------------------------------------------------
-- Timeline: optional color (Part 7: TIMELINE EVENTS lists Color
-- alongside Icon). "Author" and "Visibility" are deliberately not
-- added — Dorwy is single-user with no sharing (Part 7: PRIVATE), so
-- both would be dead weight with nothing to distinguish; "Related
-- Objects" waits for Part 11's knowledge graph, which is a better fit
-- for a real generic linking system than a bolted-on column here.
-- ---------------------------------------------------------------------
ALTER TABLE timeline_events ADD COLUMN color TEXT;

-- ---------------------------------------------------------------------
-- Search — journal entries and quotes join the same FTS5 index used
-- for media titles and notes (migration 0001).
-- ---------------------------------------------------------------------
CREATE TRIGGER IF NOT EXISTS trg_journal_ai AFTER INSERT ON journal_entries BEGIN
    INSERT INTO search_index (media_id, source_type, content)
    VALUES (NEW.media_id, 'journal', COALESCE(NEW.title, '') || ' ' || NEW.content);
END;

CREATE TRIGGER IF NOT EXISTS trg_journal_au AFTER UPDATE ON journal_entries BEGIN
    DELETE FROM search_index WHERE media_id = OLD.media_id AND source_type = 'journal' AND content = COALESCE(OLD.title, '') || ' ' || OLD.content;
    INSERT INTO search_index (media_id, source_type, content)
    VALUES (NEW.media_id, 'journal', COALESCE(NEW.title, '') || ' ' || NEW.content);
END;

CREATE TRIGGER IF NOT EXISTS trg_quotes_ai AFTER INSERT ON quotes BEGIN
    INSERT INTO search_index (media_id, source_type, content)
    VALUES (NEW.media_id, 'quote', NEW.quote_text || ' ' || COALESCE(NEW.speaker, ''));
END;

CREATE TRIGGER IF NOT EXISTS trg_quotes_au AFTER UPDATE ON quotes BEGIN
    DELETE FROM search_index WHERE media_id = OLD.media_id AND source_type = 'quote' AND content = OLD.quote_text || ' ' || COALESCE(OLD.speaker, '');
    INSERT INTO search_index (media_id, source_type, content)
    VALUES (NEW.media_id, 'quote', NEW.quote_text || ' ' || COALESCE(NEW.speaker, ''));
END;
