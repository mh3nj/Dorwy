-- Dorwy — Migration 0007: Identity System, Reference Engine & Knowledge Graph
-- Implements the persisted half of DORWY Part 11.
--
-- Design decision — additive UUIDs, not a primary-key rewrite:
-- Part 11 asks for "every object receives a UUID" and "identity should
-- never depend on human-readable values." Every table built so far
-- already satisfies the *substance* of that — internal references are
-- integer foreign keys, never titles/filenames/paths (Part 3's own
-- design). Rewriting fifteen-plus existing, tested tables from
-- INTEGER PRIMARY KEY to a UUID primary key would touch every foreign
-- key in the schema for a benefit (sync-safe identifiers) this build
-- doesn't need yet — Part 2 explicitly scopes synchronization out
-- ("FUTURE EXTENSIBILITY: ...sync — NOT now"). Instead, `object_uuids`
-- is a single, additive identity registry mapping (entity_type,
-- entity_id) -> a real UUID, assigned lazily the first time anything
-- asks for one (see identity/service.py::get_or_create_uuid). Nothing
-- about the existing schema changes; every table's integer id remains
-- the fast join key, and the UUID is the portable, human-value-free
-- identity Part 11 actually cares about — for exports, for backlinks,
-- for surviving a rename. "Future media types should automatically
-- participate in the identity system" (FUTURE EXTENSIBILITY) is true
-- by construction: a brand new entity_type never needs a migration to
-- get UUIDs, it just starts calling get_or_create_uuid.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- Permanent identifiers (PERMANENT IDENTIFIERS, IMMUTABILITY)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS object_uuids (
    entity_type TEXT NOT NULL,
    entity_id   INTEGER NOT NULL,
    uuid        TEXT NOT NULL UNIQUE,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (entity_type, entity_id)
);

-- ---------------------------------------------------------------------
-- Aliases (ALIASES — "LOTR" / "Lord of the Rings" / ...)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS aliases (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_id   INTEGER NOT NULL,
    alias       TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (entity_type, entity_id, alias)
);
CREATE INDEX IF NOT EXISTS idx_aliases_lookup ON aliases(alias);

CREATE TRIGGER IF NOT EXISTS trg_aliases_ai AFTER INSERT ON aliases
WHEN NEW.entity_type = 'media'
BEGIN
    -- Only media aliases feed the FTS index: `search()` (search/service.py)
    -- joins search_index straight back to `media`, so a person/collection
    -- alias with no matching media row would either break that join (NULL
    -- media_id) or misattribute itself (a fabricated one). Person/collection
    -- aliases are still fully resolvable — identity/service.py's own
    -- resolve_link() looks them up directly, independent of FTS.
    INSERT INTO search_index (media_id, source_type, content)
    VALUES (NEW.entity_id, 'alias', NEW.alias);
END;

CREATE TRIGGER IF NOT EXISTS trg_aliases_ad AFTER DELETE ON aliases
WHEN OLD.entity_type = 'media'
BEGIN
    DELETE FROM search_index
    WHERE media_id = OLD.entity_id AND source_type = 'alias' AND content = OLD.alias;
END;

-- ---------------------------------------------------------------------
-- The knowledge graph (REFERENCE GRAPH, WIKI STYLE LINKS, BACKLINKS,
-- CUSTOM RELATIONSHIPS). One edge table serves both: `relationship_type
-- = 'mentions'` rows are auto-derived from `[[wiki links]]` in note /
-- journal / quote text (kept in sync by identity/service.py whenever
-- that text is saved); any other `relationship_type` is a user-created
-- custom relationship ("Inspired By", "Similar To", "Watch Next", ...).
-- Both read through the exact same backlink/graph queries, per Part
-- 11's own framing — a wiki-link *is* a reference, just one the system
-- created for you instead of you typing it explicitly.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS object_references (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type       TEXT NOT NULL,
    source_id         INTEGER NOT NULL,
    target_type       TEXT NOT NULL,
    target_id         INTEGER NOT NULL,
    relationship_type TEXT NOT NULL DEFAULT 'mentions',
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (source_type, source_id, target_type, target_id, relationship_type)
);
CREATE INDEX IF NOT EXISTS idx_object_references_source ON object_references(source_type, source_id);
-- Backlinks are the reverse direction: "what points at me" — this index is the one that matters for BACKLINKS.
CREATE INDEX IF NOT EXISTS idx_object_references_target ON object_references(target_type, target_id);

-- ---------------------------------------------------------------------
-- Soft delete for media (SOFT DELETE — "move to a recycle state...
-- allow restoration... users decide when permanent deletion occurs").
-- Scoped to media specifically for this pass — see docs/ARCHITECTURE.md
-- for why the other entity types keep their existing hard-delete
-- commands rather than all being retrofitted at once.
-- ---------------------------------------------------------------------
ALTER TABLE media ADD COLUMN trashed_at TEXT;
CREATE INDEX IF NOT EXISTS idx_media_trashed ON media(trashed_at) WHERE trashed_at IS NOT NULL;
