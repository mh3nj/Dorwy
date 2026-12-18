"""Universal search (Part 2: SEARCH ENGINE, Part 4: SEARCH).

Backed by the `search_index` FTS5 virtual table, kept in sync by the
triggers defined in the schema migration. "Search should feel instant"
— FTS5 is what makes that true even across a very large library.
"""

from __future__ import annotations

import sqlite3


def _fts_query(raw_query: str) -> str:
    """Turn free text into a safe FTS5 MATCH expression.

    Wrapping each token in double quotes means punctuation in the
    user's query can't be interpreted as FTS5 query syntax, while a
    trailing `*` on the last token gives prefix matching so search
    feels responsive while the user is still typing.
    """
    tokens = [token for token in raw_query.strip().split() if token]
    if not tokens:
        return '""'
    *head, tail = tokens
    quoted = [f'"{token}"' for token in head]
    quoted.append(f'"{tail}"*')
    return " ".join(quoted)


def search(
    conn: sqlite3.Connection,
    query: str,
    limit: int = 25,
    offset: int = 0,
) -> list[dict]:
    if not query.strip():
        return []

    rows = conn.execute(
        """
        SELECT
            media.id AS media_id,
            media.title AS title,
            media.media_type AS media_type,
            search_index.source_type AS matched_on,
            bm25(search_index) AS rank
        FROM search_index
        JOIN media ON media.id = search_index.media_id
        WHERE search_index MATCH ?
          AND media.hidden = 0
        ORDER BY rank
        LIMIT ? OFFSET ?
        """,
        (_fts_query(query), limit, offset),
    ).fetchall()
    return [dict(row) for row in rows]


def count_search(conn: sqlite3.Connection, query: str) -> int:
    """How many rows a query *would* return — the live search dropdown
    shows "showing x of y" so the user knows more exists beyond the
    page currently displayed, without fetching it."""
    if not query.strip():
        return 0
    row = conn.execute(
        """
        SELECT COUNT(*) AS n
        FROM search_index
        JOIN media ON media.id = search_index.media_id
        WHERE search_index MATCH ?
          AND media.hidden = 0
        """,
        (_fts_query(query),),
    ).fetchone()
    return int(row["n"])


def rebuild_search_index(conn: sqlite3.Connection) -> dict:
    """Part 13: JOB TYPES — "Rebuild Search Index." The triggers in the
    schema migration keep `search_index` in sync on every insert/update,
    so this should never be *necessary* — it exists as a recovery tool
    for the case that matters: an index that's drifted for any reason
    (a manual DB edit, a migration hiccup) gets a clean, from-scratch
    rebuild rather than a diagnosis. Mirrors exactly what the triggers
    themselves insert, so a rebuilt index is indistinguishable from one
    that was never out of sync.
    """
    with conn:
        conn.execute("DELETE FROM search_index")

        media_rows = conn.execute("SELECT id, title, original_title, description FROM media").fetchall()
        for row in media_rows:
            content = f"{row['title']} {row['original_title'] or ''} {row['description'] or ''}"
            conn.execute(
                "INSERT INTO search_index (media_id, source_type, content) VALUES (?, 'title', ?)",
                (row["id"], content),
            )

        note_rows = conn.execute("SELECT media_id, markdown_content FROM notes").fetchall()
        for row in note_rows:
            conn.execute(
                "INSERT INTO search_index (media_id, source_type, content) VALUES (?, 'note', ?)",
                (row["media_id"], row["markdown_content"]),
            )

    return {"media_entries": len(media_rows), "note_entries": len(note_rows)}
