"""Collections — virtual folders (Part 3 & Part 4 & Part 5: COLLECTIONS).

"Collections should feel like folders. But they are virtual." Adding
media to a collection never moves, copies, or renames anything on
disk — it only ever writes a join-table row.
"""

from __future__ import annotations

import sqlite3


def create_collection(
    conn: sqlite3.Connection,
    name: str,
    description: str | None = None,
    parent_collection_id: int | None = None,
    color: str | None = None,
    icon: str | None = None,
) -> dict:
    with conn:
        cursor = conn.execute(
            """
            INSERT INTO collections (name, description, parent_collection_id, color, icon)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, description, parent_collection_id, color, icon),
        )
    return get_collection(conn, cursor.lastrowid)  # type: ignore[return-value]


def get_collection(conn: sqlite3.Connection, collection_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM collections WHERE id = ?", (collection_id,)).fetchone()
    return dict(row) if row else None


def list_collections(conn: sqlite3.Connection, parent_collection_id: int | None = None) -> list[dict]:
    """Top-level collections by default; pass a parent id for its subcollections."""
    if parent_collection_id is None:
        rows = conn.execute(
            """
            SELECT collections.*,
                   (SELECT COUNT(*) FROM media_collections WHERE collection_id = collections.id) AS item_count
            FROM collections
            WHERE parent_collection_id IS NULL
            ORDER BY pinned DESC, sort_order ASC, name ASC
            """
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT collections.*,
                   (SELECT COUNT(*) FROM media_collections WHERE collection_id = collections.id) AS item_count
            FROM collections
            WHERE parent_collection_id = ?
            ORDER BY pinned DESC, sort_order ASC, name ASC
            """,
            (parent_collection_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def add_media_to_collection(conn: sqlite3.Connection, media_id: int, collection_id: int) -> None:
    with conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO media_collections (media_id, collection_id)
            VALUES (?, ?)
            """,
            (media_id, collection_id),
        )
        conn.execute(
            "INSERT INTO history (media_id, action, details_json) VALUES (?, 'changed_collection', ?)",
            (media_id, f'{{"collection_id": {collection_id}, "op": "add"}}'),
        )


def remove_media_from_collection(conn: sqlite3.Connection, media_id: int, collection_id: int) -> None:
    with conn:
        conn.execute(
            "DELETE FROM media_collections WHERE media_id = ? AND collection_id = ?",
            (media_id, collection_id),
        )
        conn.execute(
            "INSERT INTO history (media_id, action, details_json) VALUES (?, 'changed_collection', ?)",
            (media_id, f'{{"collection_id": {collection_id}, "op": "remove"}}'),
        )


def list_collection_media(conn: sqlite3.Connection, collection_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT media.*
        FROM media
        JOIN media_collections ON media_collections.media_id = media.id
        WHERE media_collections.collection_id = ? AND media.hidden = 0
        ORDER BY media_collections.sort_order ASC, media.sort_title ASC
        """,
        (collection_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def count_collection_media(conn: sqlite3.Connection, collection_id: int) -> int:
    """Total items in a collection (same hidden=0 filter as
    list_collection_media) — feeds the paged collection grid's count."""
    row = conn.execute(
        """
        SELECT COUNT(*) AS n
        FROM media_collections
        JOIN media ON media.id = media_collections.media_id
        WHERE media_collections.collection_id = ? AND media.hidden = 0
        """,
        (collection_id,),
    ).fetchone()
    return int(row["n"])


def list_collections_for_media(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT collections.*
        FROM collections
        JOIN media_collections ON media_collections.collection_id = collections.id
        WHERE media_collections.media_id = ?
        ORDER BY collections.name ASC
        """,
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def merge_collections(conn: sqlite3.Connection, source_collection_id: int, target_collection_id: int) -> dict:
    """Part 11: MERGING — "Duplicate Collections... all references
    should automatically update. No broken links."

    Every media item and every subcollection under the source moves
    under the target, aliases and knowledge-graph edges pointing at the
    source are repointed, and the source collection is removed.
    """
    if source_collection_id == target_collection_id:
        raise ValueError("Cannot merge a collection into itself")
    if get_collection(conn, source_collection_id) is None or get_collection(conn, target_collection_id) is None:
        raise ValueError("Both collections must exist to merge them")

    with conn:
        for row in conn.execute(
            "SELECT media_id FROM media_collections WHERE collection_id = ?", (source_collection_id,)
        ).fetchall():
            conn.execute(
                "INSERT OR IGNORE INTO media_collections (media_id, collection_id) VALUES (?, ?)",
                (row["media_id"], target_collection_id),
            )
        conn.execute("DELETE FROM media_collections WHERE collection_id = ?", (source_collection_id,))
        conn.execute(
            "UPDATE collections SET parent_collection_id = ? WHERE parent_collection_id = ?",
            (target_collection_id, source_collection_id),
        )
        conn.execute(
            "UPDATE OR IGNORE aliases SET entity_id = ? WHERE entity_type = 'collection' AND entity_id = ?",
            (target_collection_id, source_collection_id),
        )
        conn.execute("DELETE FROM aliases WHERE entity_type = 'collection' AND entity_id = ?", (source_collection_id,))
        conn.execute(
            "UPDATE OR IGNORE object_references SET source_id = ? WHERE source_type = 'collection' AND source_id = ?",
            (target_collection_id, source_collection_id),
        )
        conn.execute(
            "UPDATE OR IGNORE object_references SET target_id = ? WHERE target_type = 'collection' AND target_id = ?",
            (target_collection_id, source_collection_id),
        )
        conn.execute("DELETE FROM collections WHERE id = ?", (source_collection_id,))

    return get_collection(conn, target_collection_id)  # type: ignore[return-value]
