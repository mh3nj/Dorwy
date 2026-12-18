"""Library statistics — plain aggregate counts for the sidebar's
"Statistics" section (Part 4: LEFT SIDEBAR).

This is deliberately not Part 12's full Insights Engine (trends over
time, viewing habits, derived taste profiles) — that's a substantial
subsystem of its own. This module answers the simpler question a
"Statistics" page needs on day one: how big is my library, and what
have I done with it.
"""

from __future__ import annotations

import sqlite3


def get_library_stats(conn: sqlite3.Connection) -> dict:
    # Trashed media (an imported folder was removed) must not count —
    # it's still in the database for restorability, but the user removed
    # it, so every total and the storage rollup below leave it out.
    # (Part 12: "Never store values that can be recalculated" — these
    # aggregates are computed live, so removing a folder updates the
    # Statistics page the moment it's reopened.)
    media_total = conn.execute(
        "SELECT COUNT(*) AS n FROM media WHERE hidden = 0 AND archived = 0 AND trashed_at IS NULL"
    ).fetchone()["n"]

    media_by_type = {
        row["media_type"]: row["n"]
        for row in conn.execute(
            """
            SELECT media_type, COUNT(*) AS n FROM media
            WHERE hidden = 0 AND archived = 0 AND trashed_at IS NULL
            GROUP BY media_type
            ORDER BY n DESC
            """
        ).fetchall()
    }

    def count(table: str, where: str = "") -> int:
        sql = f"SELECT COUNT(*) AS n FROM {table}" + (f" WHERE {where}" if where else "")
        return conn.execute(sql).fetchone()["n"]

    def count_media(where: str) -> int:
        return count("media", f"{where} AND hidden = 0 AND trashed_at IS NULL")

    average_rating_row = conn.execute(
        "SELECT AVG(current_rating) AS avg FROM media "
        "WHERE current_rating IS NOT NULL AND trashed_at IS NULL"
    ).fetchone()

    total_file_size_row = conn.execute(
        "SELECT SUM(media_files.file_size) AS total, COUNT(media_files.id) AS n "
        "FROM media_files JOIN media ON media.id = media_files.media_id "
        "WHERE media.trashed_at IS NULL"
    ).fetchone()

    return {
        "total_media": media_total,
        "media_by_type": media_by_type,
        "total_favorites": count_media("favorite = 1"),
        "total_pinned": count_media("pinned = 1"),
        "total_completed": count_media("completed = 1"),
        "total_notes": count("notes", "media_id IN (SELECT id FROM media WHERE trashed_at IS NULL)"),
        "total_ratings": count("ratings", "media_id IN (SELECT id FROM media WHERE trashed_at IS NULL)"),
        "average_rating": round(average_rating_row["avg"], 2) if average_rating_row["avg"] is not None else None,
        "total_collections": count("collections"),
        "total_tags": count("tags"),
        "total_bookmarks": count("bookmarks", "media_id IN (SELECT id FROM media WHERE trashed_at IS NULL)"),
        "total_watch_sessions": count(
            "watch_history", "media_id IN (SELECT id FROM media WHERE trashed_at IS NULL)"
        ),
        "total_files": total_file_size_row["n"] or 0,
        "total_file_size_bytes": total_file_size_row["total"] or 0,
    }
