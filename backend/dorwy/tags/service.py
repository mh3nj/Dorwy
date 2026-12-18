"""Tags — unlimited, many-to-many (Part 3 & Part 4: TAGS).

"User-created tags should behave exactly like built-in tags" — there's
no separate "built-in tag" table or flag here on purpose: every tag is
just a row in `tags`, created the first time it's used.
"""

from __future__ import annotations

import sqlite3


def get_or_create_tag(conn: sqlite3.Connection, name: str) -> int:
    name = name.strip()
    if not name:
        raise ValueError("Tag name cannot be empty")

    row = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
    if row is not None:
        return row["id"]

    cursor = conn.execute("INSERT INTO tags (name) VALUES (?)", (name,))
    return cursor.lastrowid


def tag_media(conn: sqlite3.Connection, media_id: int, tag_name: str) -> dict:
    with conn:
        tag_id = get_or_create_tag(conn, tag_name)
        conn.execute(
            "INSERT OR IGNORE INTO media_tags (media_id, tag_id) VALUES (?, ?)",
            (media_id, tag_id),
        )
    row = conn.execute("SELECT * FROM tags WHERE id = ?", (tag_id,)).fetchone()
    return dict(row)


def untag_media(conn: sqlite3.Connection, media_id: int, tag_name: str) -> None:
    with conn:
        conn.execute(
            """
            DELETE FROM media_tags
            WHERE media_id = ?
              AND tag_id = (SELECT id FROM tags WHERE name = ?)
            """,
            (media_id, tag_name.strip()),
        )


def list_tags_for_media(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT tags.* FROM tags
        JOIN media_tags ON media_tags.tag_id = tags.id
        WHERE media_tags.media_id = ?
        ORDER BY tags.name ASC
        """,
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_all_tags(conn: sqlite3.Connection) -> list[dict]:
    """Every tag in use, with how many media items carry it — what the
    sidebar's "Tags" section and a tag cloud both want."""
    rows = conn.execute(
        """
        SELECT tags.*, COUNT(media_tags.media_id) AS usage_count
        FROM tags
        LEFT JOIN media_tags ON media_tags.tag_id = tags.id
        GROUP BY tags.id
        ORDER BY usage_count DESC, tags.name ASC
        """
    ).fetchall()
    return [dict(row) for row in rows]


def list_media_by_tag(conn: sqlite3.Connection, tag_name: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT media.* FROM media
        JOIN media_tags ON media_tags.media_id = media.id
        JOIN tags ON tags.id = media_tags.tag_id
        WHERE tags.name = ? AND media.hidden = 0
        ORDER BY media.sort_title ASC
        """,
        (tag_name,),
    ).fetchall()
    return [dict(row) for row in rows]


def count_media_by_tag(conn: sqlite3.Connection, tag_name: str) -> int:
    """Total items tagged `tag_name` (same hidden=0 filter as
    list_media_by_tag) — feeds the paged tag grid's count."""
    row = conn.execute(
        """
        SELECT COUNT(*) AS n FROM media
        JOIN media_tags ON media_tags.media_id = media.id
        JOIN tags ON tags.id = media_tags.tag_id
        WHERE tags.name = ? AND media.hidden = 0
        """,
        (tag_name,),
    ).fetchone()
    return int(row["n"])


def merge_tags(conn: sqlite3.Connection, source_tag_id: int, target_tag_id: int) -> dict:
    """Part 11: MERGING — "Duplicate Tags... When merging, all
    references should automatically update. No broken links."

    Every media item tagged with the source tag ends up tagged with the
    target instead (duplicates from already having both are just
    ignored), any alias or knowledge-graph edge pointing at the source
    tag is repointed at the target, and the source tag is removed.
    """
    if source_tag_id == target_tag_id:
        raise ValueError("Cannot merge a tag into itself")
    source = conn.execute("SELECT * FROM tags WHERE id = ?", (source_tag_id,)).fetchone()
    target = conn.execute("SELECT * FROM tags WHERE id = ?", (target_tag_id,)).fetchone()
    if source is None or target is None:
        raise ValueError("Both tags must exist to merge them")

    with conn:
        for row in conn.execute("SELECT media_id FROM media_tags WHERE tag_id = ?", (source_tag_id,)).fetchall():
            conn.execute(
                "INSERT OR IGNORE INTO media_tags (media_id, tag_id) VALUES (?, ?)",
                (row["media_id"], target_tag_id),
            )
        conn.execute("DELETE FROM media_tags WHERE tag_id = ?", (source_tag_id,))
        conn.execute(
            "UPDATE OR IGNORE aliases SET entity_id = ? WHERE entity_type = 'tag' AND entity_id = ?",
            (target_tag_id, source_tag_id),
        )
        conn.execute("DELETE FROM aliases WHERE entity_type = 'tag' AND entity_id = ?", (source_tag_id,))
        conn.execute(
            "UPDATE OR IGNORE object_references SET source_id = ? WHERE source_type = 'tag' AND source_id = ?",
            (target_tag_id, source_tag_id),
        )
        conn.execute(
            "UPDATE OR IGNORE object_references SET target_id = ? WHERE target_type = 'tag' AND target_id = ?",
            (target_tag_id, source_tag_id),
        )
        conn.execute("DELETE FROM tags WHERE id = ?", (source_tag_id,))

    return dict(conn.execute("SELECT * FROM tags WHERE id = ?", (target_tag_id,)).fetchone())
