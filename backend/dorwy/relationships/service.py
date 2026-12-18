"""Relationships — people (actors, directors, artists, ...) and genres.

Part 3 describes both as supporting the search index and "relationships"
between media items. Both are simple many-to-many links, so they share
one module rather than two near-identical ones.
"""

from __future__ import annotations

import sqlite3


def _get_or_create_person(conn: sqlite3.Connection, name: str) -> int:
    name = name.strip()
    if not name:
        raise ValueError("Person name cannot be empty")
    row = conn.execute("SELECT id FROM people WHERE name = ?", (name,)).fetchone()
    if row is not None:
        return row["id"]
    return conn.execute("INSERT INTO people (name) VALUES (?)", (name,)).lastrowid


def _get_or_create_genre(conn: sqlite3.Connection, name: str) -> int:
    name = name.strip()
    if not name:
        raise ValueError("Genre name cannot be empty")
    row = conn.execute("SELECT id FROM genres WHERE name = ?", (name,)).fetchone()
    if row is not None:
        return row["id"]
    return conn.execute("INSERT INTO genres (name) VALUES (?)", (name,)).lastrowid


# ---- People ----

def add_person(
    conn: sqlite3.Connection,
    media_id: int,
    person_name: str,
    role: str,
    character_name: str | None = None,
    sort_order: int = 0,
) -> dict:
    role = role.strip().lower()
    if not role:
        raise ValueError("Role cannot be empty")
    with conn:
        person_id = _get_or_create_person(conn, person_name)
        conn.execute(
            """
            INSERT OR IGNORE INTO media_people (media_id, person_id, role, character_name, sort_order)
            VALUES (?, ?, ?, ?, ?)
            """,
            (media_id, person_id, role, character_name, sort_order),
        )
    row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    return {**dict(row), "role": role, "character_name": character_name}


def remove_person(conn: sqlite3.Connection, media_id: int, person_name: str, role: str) -> None:
    with conn:
        conn.execute(
            """
            DELETE FROM media_people
            WHERE media_id = ?
              AND role = ?
              AND person_id = (SELECT id FROM people WHERE name = ?)
            """,
            (media_id, role.strip().lower(), person_name.strip()),
        )


def list_people_for_media(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT people.*, media_people.role, media_people.character_name, media_people.sort_order
        FROM people
        JOIN media_people ON media_people.person_id = people.id
        WHERE media_people.media_id = ?
        ORDER BY media_people.role ASC, media_people.sort_order ASC
        """,
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_media_by_person(conn: sqlite3.Connection, person_name: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT DISTINCT media.* FROM media
        JOIN media_people ON media_people.media_id = media.id
        JOIN people ON people.id = media_people.person_id
        WHERE people.name = ? AND media.hidden = 0
        ORDER BY media.sort_title ASC
        """,
        (person_name,),
    ).fetchall()
    return [dict(row) for row in rows]


def merge_people(conn: sqlite3.Connection, source_person_id: int, target_person_id: int) -> dict:
    """Part 11: MERGING — "Duplicate Artists... all references should
    automatically update. No broken links." The classic case this is
    for: "Christopher Nolan" and "Chris Nolan" got entered as two
    different people and need to become one.
    """
    if source_person_id == target_person_id:
        raise ValueError("Cannot merge a person into themself")
    source = conn.execute("SELECT * FROM people WHERE id = ?", (source_person_id,)).fetchone()
    target = conn.execute("SELECT * FROM people WHERE id = ?", (target_person_id,)).fetchone()
    if source is None or target is None:
        raise ValueError("Both people must exist to merge them")

    with conn:
        for row in conn.execute(
            "SELECT media_id, role, character_name, sort_order FROM media_people WHERE person_id = ?",
            (source_person_id,),
        ).fetchall():
            conn.execute(
                """
                INSERT OR IGNORE INTO media_people (media_id, person_id, role, character_name, sort_order)
                VALUES (?, ?, ?, ?, ?)
                """,
                (row["media_id"], target_person_id, row["role"], row["character_name"], row["sort_order"]),
            )
        conn.execute("DELETE FROM media_people WHERE person_id = ?", (source_person_id,))
        conn.execute(
            "UPDATE OR IGNORE aliases SET entity_id = ? WHERE entity_type = 'person' AND entity_id = ?",
            (target_person_id, source_person_id),
        )
        conn.execute("DELETE FROM aliases WHERE entity_type = 'person' AND entity_id = ?", (source_person_id,))
        conn.execute(
            "UPDATE OR IGNORE object_references SET source_id = ? WHERE source_type = 'person' AND source_id = ?",
            (target_person_id, source_person_id),
        )
        conn.execute(
            "UPDATE OR IGNORE object_references SET target_id = ? WHERE target_type = 'person' AND target_id = ?",
            (target_person_id, source_person_id),
        )
        conn.execute("DELETE FROM people WHERE id = ?", (source_person_id,))

    return dict(conn.execute("SELECT * FROM people WHERE id = ?", (target_person_id,)).fetchone())


# ---- Genres ----

def add_genre(conn: sqlite3.Connection, media_id: int, genre_name: str) -> dict:
    with conn:
        genre_id = _get_or_create_genre(conn, genre_name)
        conn.execute(
            "INSERT OR IGNORE INTO media_genres (media_id, genre_id) VALUES (?, ?)",
            (media_id, genre_id),
        )
    row = conn.execute("SELECT * FROM genres WHERE id = ?", (genre_id,)).fetchone()
    return dict(row)


def remove_genre(conn: sqlite3.Connection, media_id: int, genre_name: str) -> None:
    with conn:
        conn.execute(
            """
            DELETE FROM media_genres
            WHERE media_id = ?
              AND genre_id = (SELECT id FROM genres WHERE name = ?)
            """,
            (media_id, genre_name.strip()),
        )


def list_genres_for_media(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT genres.* FROM genres
        JOIN media_genres ON media_genres.genre_id = genres.id
        WHERE media_genres.media_id = ?
        ORDER BY genres.name ASC
        """,
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_media_by_genre(conn: sqlite3.Connection, genre_name: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT media.* FROM media
        JOIN media_genres ON media_genres.media_id = media.id
        JOIN genres ON genres.id = media_genres.genre_id
        WHERE genres.name = ? AND media.hidden = 0
        ORDER BY media.sort_title ASC
        """,
        (genre_name,),
    ).fetchall()
    return [dict(row) for row in rows]
