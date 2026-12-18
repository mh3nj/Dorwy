"""The identity system (Part 11: IDENTITY SYSTEM, REFERENCE ENGINE,
LINKING & KNOWLEDGE GRAPH).

Design decision — additive UUIDs, not a primary-key rewrite: see the
long comment at the top of
`db/migrations/0007_identity_and_knowledge_graph.sql`. In short, every
table already uses integer foreign keys rather than titles/paths as
its internal reference mechanism (Part 3), which is the substance of
what Part 11 asks for; `object_uuids` adds the portable, human-value-
free identifier on top, assigned lazily via :func:`get_or_create_uuid`
rather than requiring every creation path across a dozen modules to
remember to register one.

This module is the single place that knows about every entity type in
the system (`ENTITY_TABLES`) — new entity types register here, not by
scattering knowledge of "how do I look up a person's name" across
every caller.
"""

from __future__ import annotations

import re
import sqlite3
import uuid as uuid_module

# entity_type -> {table, label_col}. label_col is None for entities with
# no short natural name (notes, quotes) — describe_entity() falls back
# to an excerpt of their main text field for those instead.
ENTITY_TABLES: dict[str, dict] = {
    "media": {"table": "media", "label_col": "title"},
    "person": {"table": "people", "label_col": "name"},
    "collection": {"table": "collections", "label_col": "name"},
    "tag": {"table": "tags", "label_col": "name"},
    "genre": {"table": "genres", "label_col": "name"},
    "franchise": {"table": "franchises", "label_col": "name"},
    "note": {"table": "notes", "label_col": None},
    "journal_entry": {"table": "journal_entries", "label_col": "title"},
    "quote": {"table": "quotes", "label_col": None},
    "favorite_scene": {"table": "favorite_scenes", "label_col": "scene_name"},
    "bookmark": {"table": "bookmarks", "label_col": "name"},
    "snapshot": {"table": "snapshots", "label_col": "label"},
    "automation_rule": {"table": "automation_rules", "label_col": "name"},
    "attachment": {"table": "attachments", "label_col": "name"},
}

# The objects someone would plausibly write `[[Title]]` to point at
# (Part 11's own WIKI STYLE LINKS examples: a movie, a person, a
# collection). Every entity type still gets a UUID and can be the
# *target* of a custom relationship — this list only narrows what
# wiki-link resolution searches through.
LINKABLE_ENTITY_TYPES = ("media", "person", "collection")

_TEXT_FALLBACK_COLUMN = {"note": "markdown_content", "quote": "quote_text"}

WIKI_LINK_RE = re.compile(r"\[\[([^\[\]]+)\]\]")


def _entity_info(entity_type: str) -> dict:
    info = ENTITY_TABLES.get(entity_type)
    if info is None:
        raise ValueError(f"Unknown entity_type: {entity_type!r}. Known: {sorted(ENTITY_TABLES)}")
    return info


def entity_exists(conn: sqlite3.Connection, entity_type: str, entity_id: int) -> bool:
    info = _entity_info(entity_type)
    row = conn.execute(f"SELECT 1 FROM {info['table']} WHERE id = ?", (entity_id,)).fetchone()
    return row is not None


def describe_entity(conn: sqlite3.Connection, entity_type: str, entity_id: int) -> str | None:
    """A short human-readable label — what a backlink or graph edge shows
    the user, never used as a reference internally (Part 11: INTERNAL
    REFERENCES — "Never use titles as references")."""
    info = _entity_info(entity_type)
    if info["label_col"]:
        row = conn.execute(
            f"SELECT {info['label_col']} FROM {info['table']} WHERE id = ?", (entity_id,)
        ).fetchone()
        return row[0] if row else None

    text_col = _TEXT_FALLBACK_COLUMN.get(entity_type)
    if text_col:
        row = conn.execute(f"SELECT {text_col} FROM {info['table']} WHERE id = ?", (entity_id,)).fetchone()
        if row and row[0]:
            text = " ".join(row[0].split())
            return text[:60] + ("..." if len(text) > 60 else "")
    return None


# ---------------------------------------------------------------------
# Permanent identifiers
# ---------------------------------------------------------------------

def get_or_create_uuid(conn: sqlite3.Connection, entity_type: str, entity_id: int) -> str:
    _entity_info(entity_type)
    row = conn.execute(
        "SELECT uuid FROM object_uuids WHERE entity_type = ? AND entity_id = ?",
        (entity_type, entity_id),
    ).fetchone()
    if row is not None:
        return row["uuid"]

    new_uuid = str(uuid_module.uuid4())
    with conn:
        conn.execute(
            "INSERT INTO object_uuids (entity_type, entity_id, uuid) VALUES (?, ?, ?)",
            (entity_type, entity_id, new_uuid),
        )
    return new_uuid


def resolve_uuid(conn: sqlite3.Connection, uuid_value: str) -> dict | None:
    row = conn.execute(
        "SELECT entity_type, entity_id FROM object_uuids WHERE uuid = ?", (uuid_value,)
    ).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------------
# Aliases
# ---------------------------------------------------------------------

def add_alias(conn: sqlite3.Connection, entity_type: str, entity_id: int, alias: str) -> dict:
    _entity_info(entity_type)
    alias = alias.strip()
    if not alias:
        raise ValueError("Alias cannot be empty")
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO aliases (entity_type, entity_id, alias) VALUES (?, ?, ?)",
            (entity_type, entity_id, alias),
        )
    return {"entity_type": entity_type, "entity_id": entity_id, "alias": alias}


def remove_alias(conn: sqlite3.Connection, entity_type: str, entity_id: int, alias: str) -> None:
    with conn:
        conn.execute(
            "DELETE FROM aliases WHERE entity_type = ? AND entity_id = ? AND alias = ?",
            (entity_type, entity_id, alias.strip()),
        )


def list_aliases(conn: sqlite3.Connection, entity_type: str, entity_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT alias FROM aliases WHERE entity_type = ? AND entity_id = ? ORDER BY alias ASC",
        (entity_type, entity_id),
    ).fetchall()
    return [row["alias"] for row in rows]


# ---------------------------------------------------------------------
# Wiki-style links & resolution (LINK RESOLUTION: exact match > UUID >
# alias > alternative title > original title, "users always retain
# control" when more than one candidate matches)
# ---------------------------------------------------------------------

def find_wiki_links(text: str) -> list[str]:
    if not text:
        return []
    seen: list[str] = []
    for match in WIKI_LINK_RE.finditer(text):
        label = match.group(1).strip()
        if label and label not in seen:
            seen.append(label)
    return seen


def resolve_link(conn: sqlite3.Connection, text: str) -> dict:
    """Resolve one `[[Title]]`-style query. Returns every candidate found
    plus `exact`: True only when there's a single unambiguous best match
    (a real UUID, or exactly one exact title/name/alias hit) — the
    caller (sync_references_from_text, or a UI picker) decides what to
    do with an ambiguous or empty result; this function never guesses.
    """
    text = text.strip()
    if not text:
        return {"query": text, "exact": False, "matches": []}

    uuid_hit = resolve_uuid(conn, text)
    if uuid_hit is not None:
        label = describe_entity(conn, uuid_hit["entity_type"], uuid_hit["entity_id"])
        match = {**uuid_hit, "label": label, "match_kind": "uuid", "uuid": text}
        return {"query": text, "exact": True, "matches": [match]}

    exact_matches: list[dict] = []
    for entity_type in LINKABLE_ENTITY_TYPES:
        info = ENTITY_TABLES[entity_type]
        rows = conn.execute(
            f"SELECT id, {info['label_col']} AS label FROM {info['table']} "
            f"WHERE {info['label_col']} = ? COLLATE NOCASE",
            (text,),
        ).fetchall()
        for row in rows:
            exact_matches.append(
                {"entity_type": entity_type, "entity_id": row["id"], "label": row["label"], "match_kind": "exact_title"}
            )

    if not exact_matches:
        rows = conn.execute(
            "SELECT id, title AS label FROM media WHERE original_title = ? COLLATE NOCASE", (text,)
        ).fetchall()
        for row in rows:
            exact_matches.append(
                {"entity_type": "media", "entity_id": row["id"], "label": row["label"], "match_kind": "original_title"}
            )

    if not exact_matches:
        rows = conn.execute(
            "SELECT entity_type, entity_id, alias AS label FROM aliases WHERE alias = ? COLLATE NOCASE",
            (text,),
        ).fetchall()
        for row in rows:
            if row["entity_type"] in LINKABLE_ENTITY_TYPES:
                exact_matches.append(
                    {"entity_type": row["entity_type"], "entity_id": row["entity_id"], "label": row["label"], "match_kind": "alias"}
                )

    if exact_matches:
        for match in exact_matches:
            match["uuid"] = get_or_create_uuid(conn, match["entity_type"], match["entity_id"])
        return {"query": text, "exact": len(exact_matches) == 1, "matches": exact_matches}

    # Nothing exact: fall back to a partial match so the user still has
    # candidates to choose from instead of a dead end.
    partial_matches: list[dict] = []
    like_pattern = f"%{text}%"
    for entity_type in LINKABLE_ENTITY_TYPES:
        info = ENTITY_TABLES[entity_type]
        rows = conn.execute(
            f"SELECT id, {info['label_col']} AS label FROM {info['table']} "
            f"WHERE {info['label_col']} LIKE ? COLLATE NOCASE LIMIT 5",
            (like_pattern,),
        ).fetchall()
        for row in rows:
            partial_matches.append(
                {"entity_type": entity_type, "entity_id": row["id"], "label": row["label"], "match_kind": "partial"}
            )
    for match in partial_matches:
        match["uuid"] = get_or_create_uuid(conn, match["entity_type"], match["entity_id"])
    return {"query": text, "exact": False, "matches": partial_matches}


def sync_references_from_text(conn: sqlite3.Connection, source_type: str, source_id: int, text: str) -> dict:
    """Re-derive `mentions` edges from `[[wiki links]]` in `text`.

    Called after every save of a note/journal entry/quote (see cli.py's
    wrappers) — "The interface should automatically resolve links" and
    "Backlinks should update automatically." Always replaces this
    source's *entire* set of auto-derived edges rather than diffing, so
    removing a link from the text removes the backlink too.

    Only unambiguous matches (`exact`) become an edge automatically;
    everything else is reported back instead of guessed at, per Part
    11's "users always retain control."
    """
    _entity_info(source_type)
    labels = find_wiki_links(text)

    resolved: list[dict] = []
    ambiguous: list[dict] = []
    unresolved: list[str] = []

    # Its own transaction — resolve_link()/get_or_create_uuid() below
    # open their own too, and sqlite3's `with conn:` blocks don't nest
    # (see set_completed's automatic-snapshot call for the same rule).
    with conn:
        conn.execute(
            "DELETE FROM object_references WHERE source_type = ? AND source_id = ? AND relationship_type = 'mentions'",
            (source_type, source_id),
        )

    for label in labels:
        result = resolve_link(conn, label)
        if result["exact"] and result["matches"]:
            match = result["matches"][0]
            with conn:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO object_references
                        (source_type, source_id, target_type, target_id, relationship_type)
                    VALUES (?, ?, ?, ?, 'mentions')
                    """,
                    (source_type, source_id, match["entity_type"], match["entity_id"]),
                )
            resolved.append({"query": label, **match})
        elif result["matches"]:
            ambiguous.append({"query": label, "candidates": result["matches"]})
        else:
            unresolved.append(label)

    return {"resolved": resolved, "ambiguous": ambiguous, "unresolved": unresolved}


# ---------------------------------------------------------------------
# Custom relationships & backlinks (REFERENCE GRAPH, BACKLINKS, CUSTOM
# RELATIONSHIPS)
# ---------------------------------------------------------------------

def add_relationship(
    conn: sqlite3.Connection, source_type: str, source_id: int, target_type: str, target_id: int, relationship_type: str
) -> dict:
    _entity_info(source_type)
    _entity_info(target_type)
    relationship_type = relationship_type.strip().lower().replace(" ", "_")
    if not relationship_type:
        raise ValueError("relationship_type cannot be empty")
    if relationship_type == "mentions":
        raise ValueError("'mentions' is reserved for auto-derived wiki-links")
    with conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO object_references
                (source_type, source_id, target_type, target_id, relationship_type)
            VALUES (?, ?, ?, ?, ?)
            """,
            (source_type, source_id, target_type, target_id, relationship_type),
        )
    return {
        "source_type": source_type,
        "source_id": source_id,
        "target_type": target_type,
        "target_id": target_id,
        "relationship_type": relationship_type,
    }


def remove_relationship(
    conn: sqlite3.Connection, source_type: str, source_id: int, target_type: str, target_id: int, relationship_type: str
) -> None:
    with conn:
        conn.execute(
            """
            DELETE FROM object_references
            WHERE source_type = ? AND source_id = ? AND target_type = ? AND target_id = ? AND relationship_type = ?
            """,
            (source_type, source_id, target_type, target_id, relationship_type),
        )


def list_relationships(conn: sqlite3.Connection, source_type: str, source_id: int) -> list[dict]:
    """Outgoing edges — both auto-derived `mentions` and custom relationships."""
    rows = conn.execute(
        "SELECT * FROM object_references WHERE source_type = ? AND source_id = ? ORDER BY created_at DESC",
        (source_type, source_id),
    ).fetchall()
    results = [dict(row) for row in rows]
    for row in results:
        row["target_label"] = describe_entity(conn, row["target_type"], row["target_id"])
        row["target_exists"] = entity_exists(conn, row["target_type"], row["target_id"])
    return results


def list_backlinks(conn: sqlite3.Connection, target_type: str, target_id: int) -> list[dict]:
    """BACKLINKS: everything that references this object."""
    rows = conn.execute(
        "SELECT * FROM object_references WHERE target_type = ? AND target_id = ? ORDER BY created_at DESC",
        (target_type, target_id),
    ).fetchall()
    results = [dict(row) for row in rows]
    for row in results:
        row["source_label"] = describe_entity(conn, row["source_type"], row["source_id"])
        row["source_exists"] = entity_exists(conn, row["source_type"], row["source_id"])
    return results


# ---------------------------------------------------------------------
# Reference validation (REFERENCE VALIDATION: "Dorwy should
# automatically detect: Broken references, Missing targets, Deleted
# objects... Offer repair tools whenever practical.")
# ---------------------------------------------------------------------

def validate_references(conn: sqlite3.Connection) -> dict:
    rows = [dict(row) for row in conn.execute("SELECT * FROM object_references").fetchall()]
    broken = []
    for row in rows:
        try:
            source_ok = entity_exists(conn, row["source_type"], row["source_id"])
            target_ok = entity_exists(conn, row["target_type"], row["target_id"])
        except ValueError:
            source_ok = target_ok = False
        if not source_ok or not target_ok:
            broken.append({**row, "source_exists": source_ok, "target_exists": target_ok})
    return {"checked": len(rows), "broken": broken}


def repair_broken_references(conn: sqlite3.Connection) -> dict:
    """The automatic-cleanup half of 'offer repair tools whenever
    practical' — there's no way to guess what a dangling edge was
    supposed to point at, so repair here means removing it, not
    relinking it (relinking is a human picking a new target via
    resolve_link + add_relationship)."""
    report = validate_references(conn)
    ids = [row["id"] for row in report["broken"]]
    if ids:
        with conn:
            placeholders = ", ".join("?" for _ in ids)
            conn.execute(f"DELETE FROM object_references WHERE id IN ({placeholders})", ids)
    return {"removed": len(ids), "removed_ids": ids}
