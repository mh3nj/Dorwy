"""The Insights Engine (Part 12): personal media profiles, rating
trends, the Personal Importance Score, activity timelines, and
type/collection/tag analytics.

The whole module follows one rule from the spec's own CORE PHILOSOPHY
and DERIVED DATA sections: "Nothing should be guessed... All Derived
Data should be reproducible. Never store values that can be
recalculated." Every function here is a read-only aggregation over
tables that already exist (ratings, watch_history, notes,
journal_entries, quotes, favorite_scenes, snapshots, bookmarks,
timeline_events, collections, tags) — this migration added zero new
tables, because there was nothing that needed persisting. The one
exception, `personal_importance_enabled`, isn't derived data at all;
it's a user preference, so it lives in the existing `settings` table
like every other one.

TRANSPARENCY ("Users should always understand... which data
contributed. No hidden algorithms.") is why
:func:`get_personal_importance_score` returns its `breakdown` field
alongside the total, instead of just a number.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta

from dorwy.settings.service import get_setting

# Part 3's media_type values, grouped into the three activity kinds the
# spec's MEDIA PROFILE, LEARNING INSIGHTS, and MUSIC INSIGHTS sections
# each ask about. Concert and Lecture aren't explicitly assigned in the
# spec's own MEDIA TYPES list — Concert is treated as something you
# watch, Lecture as something you learn from, matching how each is
# actually consumed.
LISTEN_TYPES = {
    "music", "album", "single", "ep", "music_video",
    "audiobook", "audiobook_chapter",
    "podcast", "podcast_episode",
}
LEARN_TYPES = {"course", "course_module", "course_lesson", "lecture", "talk"}


def _activity_category(media_type: str) -> str:
    if media_type in LISTEN_TYPES:
        return "listen"
    if media_type in LEARN_TYPES:
        return "learn"
    return "watch"


def _self_and_descendant_ids(conn: sqlite3.Connection, media_id: int) -> list[int]:
    """A series' watch activity lives on its episodes, not the series
    row itself — every profile/insight function scopes its queries to
    "this item and everything under it" so a TV series or course shows
    numbers that actually mean something."""
    ids = [media_id]
    frontier = [media_id]
    while frontier:
        placeholders = ",".join("?" * len(frontier))
        rows = conn.execute(
            f"SELECT id FROM media WHERE parent_media_id IN ({placeholders})", frontier
        ).fetchall()
        frontier = [row["id"] for row in rows]
        ids.extend(frontier)
    return ids


def _count(conn: sqlite3.Connection, table: str, ids: list[int], extra_where: str = "") -> int:
    placeholders = ",".join("?" * len(ids))
    sql = f"SELECT COUNT(*) AS n FROM {table} WHERE media_id IN ({placeholders})"
    if extra_where:
        sql += f" AND {extra_where}"
    return conn.execute(sql, ids).fetchone()["n"]


def _session_hours(sessions: list[sqlite3.Row]) -> float:
    """Sum of finished-minus-started durations, in hours. Sessions with
    no `finished_at` (still open, or duration was never recorded)
    simply don't contribute — there's nothing to guess here."""
    total_seconds = 0.0
    for session in sessions:
        if not session["finished_at"]:
            continue
        try:
            started = datetime.fromisoformat(session["started_at"])
            finished = datetime.fromisoformat(session["finished_at"])
        except (ValueError, TypeError):
            continue
        total_seconds += max((finished - started).total_seconds(), 0)
    return round(total_seconds / 3600, 2)


def _session_dates(sessions: list[sqlite3.Row]) -> list[date]:
    dates = []
    for session in sessions:
        try:
            dates.append(datetime.fromisoformat(session["started_at"]).date())
        except (ValueError, TypeError):
            continue
    return sorted(set(dates))


def _streaks(sorted_dates: list[date]) -> dict:
    """Longest run of consecutive days, and whether that run reaches
    all the way to today (i.e. is still active)."""
    if not sorted_dates:
        return {"current_streak_days": 0, "longest_streak_days": 0}

    longest = current = 1
    for previous, current_date in zip(sorted_dates, sorted_dates[1:]):
        if current_date - previous == timedelta(days=1):
            current += 1
            longest = max(longest, current)
        elif current_date == previous:
            continue
        else:
            current = 1

    today = date.today()
    last_active = sorted_dates[-1]
    if last_active < today - timedelta(days=1):
        current_streak = 0  # the streak already broke
    else:
        current_streak = 1
        for previous, current_date in zip(reversed(sorted_dates[:-1]), reversed(sorted_dates[1:])):
            if current_date - previous == timedelta(days=1):
                current_streak += 1
            else:
                break

    return {"current_streak_days": current_streak, "longest_streak_days": longest}


# ---------------------------------------------------------------------
# Personal Media Profile (Part 12: MEDIA PROFILE)
# ---------------------------------------------------------------------

def get_media_profile(conn: sqlite3.Connection, media_id: int) -> dict:
    media = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
    if media is None:
        raise ValueError(f"No such media item: {media_id}")

    ids = _self_and_descendant_ids(conn, media_id)
    placeholders = ",".join("?" * len(ids))
    sessions = conn.execute(
        f"SELECT * FROM watch_history WHERE media_id IN ({placeholders}) ORDER BY started_at",
        ids,
    ).fetchall()

    category = _activity_category(media["media_type"])
    session_count = len(sessions)

    if media["completed"]:
        completion_status = "completed"
    elif session_count:
        completion_status = "in_progress"
    else:
        completion_status = "not_started"

    profile = {
        "media_id": media_id,
        "title": media["title"],
        "media_type": media["media_type"],
        "activity_category": category,
        "first_opened": sessions[0]["started_at"] if sessions else None,
        "last_opened": sessions[-1]["started_at"] if sessions else None,
        "completion_status": completion_status,
        "current_rating": media["current_rating"],
        "rating_history": conn.execute(
            "SELECT * FROM ratings WHERE media_id = ? ORDER BY rated_at", (media_id,)
        ).fetchall(),
        "journal_count": _count(conn, "journal_entries", ids),
        "notes_count": _count(conn, "notes", ids),
        "bookmarks_count": _count(conn, "bookmarks", ids),
        "favorite_scenes_count": _count(conn, "favorite_scenes", ids),
        "quotes_count": _count(conn, "quotes", ids),
        "snapshots_count": _count(conn, "snapshots", ids),
        "timeline_events_count": _count(conn, "timeline_events", ids),
        "collections_count": conn.execute(
            f"SELECT COUNT(DISTINCT collection_id) AS n FROM media_collections WHERE media_id IN ({placeholders})",
            ids,
        ).fetchone()["n"],
        "tags_count": conn.execute(
            f"SELECT COUNT(DISTINCT tag_id) AS n FROM media_tags WHERE media_id IN ({placeholders})", ids
        ).fetchone()["n"],
    }
    profile["rating_history"] = [dict(row) for row in profile["rating_history"]]
    profile[{"watch": "watch_count", "listen": "listen_count", "learn": "learning_sessions"}[category]] = (
        session_count
    )
    return profile


# ---------------------------------------------------------------------
# Rating History / Trend (Part 12: RATING HISTORY — "2019 -> 6, 2021 -> 8...")
# ---------------------------------------------------------------------

def get_rating_trend(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    """One point per year: the last rating recorded that year — the
    opinion the user actually landed on, not an average of however many
    times they re-rated it that year."""
    rows = conn.execute(
        "SELECT overall, rated_at FROM ratings WHERE media_id = ? AND overall IS NOT NULL ORDER BY rated_at",
        (media_id,),
    ).fetchall()
    by_year: dict[str, float] = {}
    for row in rows:
        year = row["rated_at"][:4]
        by_year[year] = row["overall"]  # later rows overwrite earlier ones within the same year
    return [{"year": year, "rating": rating} for year, rating in sorted(by_year.items())]


# ---------------------------------------------------------------------
# Personal Importance Score (Part 12: PERSONAL IMPORTANCE SCORE)
# ---------------------------------------------------------------------

# Weights are the entire algorithm — this dict *is* the transparency
# the spec asks for. Nothing about the score exists outside these
# numbers and the counts each one multiplies.
IMPORTANCE_WEIGHTS = {
    "watch_or_listen_sessions": 3,
    "learning_hours": 2,
    "journal_entries": 4,
    "notes": 2,
    "quotes": 2,
    "bookmarks": 1,
    "snapshots": 3,
    "timeline_events": 1,
    "favorite": 15,
    "pinned": 10,
}


def get_personal_importance_score(conn: sqlite3.Connection, media_id: int) -> dict | None:
    if get_setting(conn, "personal_importance_enabled", "true") == "false":
        return None

    profile = get_media_profile(conn, media_id)
    media = conn.execute("SELECT favorite, pinned FROM media WHERE id = ?", (media_id,)).fetchone()
    ids = _self_and_descendant_ids(conn, media_id)
    placeholders = ",".join("?" * len(ids))
    sessions = conn.execute(
        f"SELECT * FROM watch_history WHERE media_id IN ({placeholders})", ids
    ).fetchall()

    session_count = (
        profile.get("watch_count") or profile.get("listen_count") or profile.get("learning_sessions") or 0
    )
    factors = {
        "watch_or_listen_sessions": session_count if profile["activity_category"] != "learn" else 0,
        "learning_hours": _session_hours(sessions) if profile["activity_category"] == "learn" else 0,
        "journal_entries": profile["journal_count"],
        "notes": profile["notes_count"],
        "quotes": profile["quotes_count"],
        "bookmarks": profile["bookmarks_count"],
        "snapshots": profile["snapshots_count"],
        "timeline_events": profile["timeline_events_count"],
        "favorite": 1 if media["favorite"] else 0,
        "pinned": 1 if media["pinned"] else 0,
    }
    breakdown = [
        {"factor": name, "count": factors[name], "weight": weight, "contribution": round(factors[name] * weight, 2)}
        for name, weight in IMPORTANCE_WEIGHTS.items()
    ]
    total = round(sum(item["contribution"] for item in breakdown), 2)
    return {"media_id": media_id, "score": total, "breakdown": breakdown}


def set_personal_importance_enabled(conn: sqlite3.Connection, enabled: bool) -> None:
    from dorwy.settings.service import set_setting

    set_setting(conn, "personal_importance_enabled", "true" if enabled else "false")


# ---------------------------------------------------------------------
# Activity Timeline (Part 12: ACTIVITY TIMELINE)
# ---------------------------------------------------------------------

def get_activity_timeline(conn: sqlite3.Connection, media_id: int | None = None) -> dict:
    if media_id is not None:
        ids = _self_and_descendant_ids(conn, media_id)
        placeholders = ",".join("?" * len(ids))
        sessions = conn.execute(
            f"SELECT * FROM watch_history WHERE media_id IN ({placeholders}) ORDER BY started_at", ids
        ).fetchall()
        first_imported_row = conn.execute(
            f"SELECT MIN(imported_at) AS t FROM media WHERE id IN ({placeholders})", ids
        ).fetchone()
        recent_activity = [
            dict(row)
            for row in conn.execute(
                f"SELECT * FROM history WHERE media_id IN ({placeholders}) ORDER BY created_at DESC LIMIT 20", ids
            ).fetchall()
        ]
    else:
        sessions = conn.execute("SELECT * FROM watch_history ORDER BY started_at").fetchall()
        first_imported_row = conn.execute("SELECT MIN(imported_at) AS t FROM media").fetchone()
        recent_activity = [
            dict(row) for row in conn.execute("SELECT * FROM history ORDER BY created_at DESC LIMIT 20").fetchall()
        ]

    session_dates = _session_dates(sessions)

    longest_break_days = 0
    for previous, current_date in zip(session_dates, session_dates[1:]):
        longest_break_days = max(longest_break_days, (current_date - previous).days)

    year_counts = Counter(d.year for d in session_dates)
    month_counts = Counter(f"{d.year}-{d.month:02d}" for d in session_dates)

    return {
        "first_imported": first_imported_row["t"],
        "first_viewed": sessions[0]["started_at"] if sessions else None,
        "most_recent_viewing": sessions[-1]["started_at"] if sessions else None,
        "longest_break_days": longest_break_days,
        "most_active_year": year_counts.most_common(1)[0][0] if year_counts else None,
        "most_active_month": month_counts.most_common(1)[0][0] if month_counts else None,
        "recent_activity": recent_activity,
    }


# ---------------------------------------------------------------------
# Learning Insights (Part 12: LEARNING INSIGHTS — courses)
# ---------------------------------------------------------------------

def get_learning_insights(conn: sqlite3.Connection, media_id: int) -> dict:
    media = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
    if media is None:
        raise ValueError(f"No such media item: {media_id}")

    lessons = conn.execute(
        "SELECT * FROM media WHERE parent_media_id = ? ORDER BY sort_order", (media_id,)
    ).fetchall()
    lessons_completed = sum(1 for lesson in lessons if lesson["completed"])

    ids = _self_and_descendant_ids(conn, media_id)
    placeholders = ",".join("?" * len(ids))
    sessions = conn.execute(
        f"SELECT * FROM watch_history WHERE media_id IN ({placeholders}) ORDER BY started_at", ids
    ).fetchall()

    per_lesson_sessions = Counter(session["media_id"] for session in sessions)
    most_reviewed = [
        {"media_id": lesson["id"], "title": lesson["title"], "session_count": per_lesson_sessions.get(lesson["id"], 0)}
        for lesson in lessons
    ]
    most_reviewed = sorted(most_reviewed, key=lambda row: row["session_count"], reverse=True)[:5]

    return {
        "media_id": media_id,
        "lessons_completed": lessons_completed,
        "lessons_remaining": len(lessons) - lessons_completed,
        "hours_studied": _session_hours(sessions),
        "study_sessions": len(sessions),
        **_streaks(_session_dates(sessions)),
        "most_reviewed_lessons": most_reviewed,
        "notes_written": _count(conn, "notes", ids),
        "journal_entries": _count(conn, "journal_entries", ids),
        "bookmarks": _count(conn, "bookmarks", ids),
    }


# ---------------------------------------------------------------------
# Music Insights (Part 12: MUSIC INSIGHTS)
# ---------------------------------------------------------------------

def get_music_insights(conn: sqlite3.Connection, media_id: int | None = None) -> dict:
    """Library-wide when `media_id` is omitted, scoped to one
    album/artist item (and its tracks) otherwise."""
    if media_id is not None:
        ids = _self_and_descendant_ids(conn, media_id)
        placeholders = ",".join("?" * len(ids))
        type_filter = f"id IN ({placeholders})"
        type_params: list = ids
    else:
        type_placeholders = ",".join("?" * len(LISTEN_TYPES))
        type_filter = f"media_type IN ({type_placeholders})"
        type_params = list(LISTEN_TYPES)

    songs = conn.execute(f"SELECT * FROM media WHERE {type_filter}", type_params).fetchall()
    song_ids = [song["id"] for song in songs]
    if not song_ids:
        return {
            "listen_count": 0, "listening_time_hours": 0, "favorite_songs": [], "favorite_albums": [],
            "favorite_artists": [], "most_played_tracks": [], "lyric_usage": 0, "bookmarks": 0,
        }
    song_placeholders = ",".join("?" * len(song_ids))

    sessions = conn.execute(
        f"SELECT * FROM watch_history WHERE media_id IN ({song_placeholders})", song_ids
    ).fetchall()
    per_song_sessions = Counter(session["media_id"] for session in sessions)
    by_id = {song["id"]: song for song in songs}
    most_played = [
        {"media_id": media_id_, "title": by_id[media_id_]["title"], "play_count": count}
        for media_id_, count in per_song_sessions.most_common(10)
        if media_id_ in by_id
    ]

    favorite_artists = [
        dict(row)
        for row in conn.execute(
            f"""
            SELECT people.id, people.name, COUNT(*) AS song_count
            FROM media_people
            JOIN people ON people.id = media_people.person_id
            WHERE media_people.media_id IN ({song_placeholders}) AND media_people.role = 'artist'
              AND media_people.media_id IN (
                  SELECT id FROM media WHERE favorite = 1 AND {type_filter}
              )
            GROUP BY people.id ORDER BY song_count DESC LIMIT 10
            """,
            song_ids + type_params,
        ).fetchall()
    ]

    return {
        "listen_count": len(sessions),
        "listening_time_hours": _session_hours(sessions),
        "favorite_songs": [
            {"media_id": song["id"], "title": song["title"]} for song in songs if song["favorite"]
        ][:25],
        "favorite_albums": [
            {"media_id": song["id"], "title": song["title"]}
            for song in songs
            if song["favorite"] and song["media_type"] == "album"
        ],
        "favorite_artists": favorite_artists,
        "most_played_tracks": most_played,
        "lyric_usage": conn.execute(
            f"SELECT COUNT(DISTINCT media_id) AS n FROM lyrics WHERE media_id IN ({song_placeholders})", song_ids
        ).fetchone()["n"],
        "bookmarks": _count(conn, "bookmarks", song_ids),
    }


# ---------------------------------------------------------------------
# Movie Insights (Part 12: MOVIE INSIGHTS)
# ---------------------------------------------------------------------

def get_movie_insights(conn: sqlite3.Connection, media_id: int) -> dict:
    ids = _self_and_descendant_ids(conn, media_id)
    placeholders = ",".join("?" * len(ids))
    sessions = conn.execute(
        f"SELECT * FROM watch_history WHERE media_id IN ({placeholders}) ORDER BY started_at", ids
    ).fetchall()
    completion_history = [
        dict(row)
        for row in conn.execute(
            f"SELECT * FROM history WHERE media_id IN ({placeholders}) AND action = 'completed' ORDER BY created_at",
            ids,
        ).fetchall()
    ]

    return {
        "media_id": media_id,
        "watch_count": len(sessions),
        "viewing_history": [dict(row) for row in sessions],
        "completion_history": completion_history,
        "favorite_scenes_count": _count(conn, "favorite_scenes", ids),
        "quotes_count": _count(conn, "quotes", ids),
        "bookmarks_count": _count(conn, "bookmarks", ids),
        "journal_entries_count": _count(conn, "journal_entries", ids),
    }


# ---------------------------------------------------------------------
# Library Insights (Part 12: LIBRARY INSIGHTS)
# ---------------------------------------------------------------------

def get_library_insights(conn: sqlite3.Connection) -> dict:
    """Everything `stats.get_library_stats` already answers, plus the
    deeper, Part-12-specific numbers: storage used, theme count,
    automation rule count, and a rollup of import runs. Workspace Usage
    (Part 10/12) isn't included — no `workspaces` table exists in this
    build (documented in docs/ARCHITECTURE.md)."""
    from dorwy.stats.service import get_library_stats

    base = get_library_stats(conn)
    storage_row = conn.execute("SELECT COALESCE(SUM(file_size), 0) AS total FROM media_files").fetchone()
    themes_count = conn.execute("SELECT COUNT(*) AS n FROM themes").fetchone()["n"]
    automation_rules_count = conn.execute("SELECT COUNT(*) AS n FROM automation_rules").fetchone()["n"]
    import_runs = [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM import_runs ORDER BY started_at DESC LIMIT 10"
        ).fetchall()
    ]

    return {
        **base,
        "storage_used_bytes": storage_row["total"],
        "themes_count": themes_count,
        "automation_rules_count": automation_rules_count,
        "recent_import_runs": import_runs,
    }


# ---------------------------------------------------------------------
# Collection Insights (Part 12: COLLECTION INSIGHTS)
# ---------------------------------------------------------------------

def get_collection_insights(conn: sqlite3.Connection, collection_id: int) -> dict:
    collection = conn.execute("SELECT * FROM collections WHERE id = ?", (collection_id,)).fetchone()
    if collection is None:
        raise ValueError(f"No such collection: {collection_id}")

    media_rows = conn.execute(
        """
        SELECT media.* FROM media
        JOIN media_collections ON media_collections.media_id = media.id
        WHERE media_collections.collection_id = ?
        """,
        (collection_id,),
    ).fetchall()

    if not media_rows:
        return {
            "collection_id": collection_id, "media_count": 0, "average_rating": None, "favorite_count": 0,
            "completion_rate": 0, "watch_time_hours": 0, "listening_time_hours": 0, "learning_time_hours": 0,
            "recently_added": [],
        }

    media_ids = [row["id"] for row in media_rows]
    ratings = [row["current_rating"] for row in media_rows if row["current_rating"] is not None]
    completed = sum(1 for row in media_rows if row["completed"])

    # Watch time has to look past each member's own row: a collection
    # holds series/courses/albums, and (same as get_media_profile) the
    # actual watch_history rows live on their episodes/lessons/tracks,
    # not the container itself.
    session_scope_ids: list[int] = []
    for media_id in media_ids:
        session_scope_ids.extend(_self_and_descendant_ids(conn, media_id))
    session_placeholders = ",".join("?" * len(session_scope_ids))
    sessions = conn.execute(
        f"SELECT watch_history.*, media.media_type FROM watch_history "
        f"JOIN media ON media.id = watch_history.media_id WHERE watch_history.media_id IN ({session_placeholders})",
        session_scope_ids,
    ).fetchall()

    hours_by_category = {"watch": 0.0, "listen": 0.0, "learn": 0.0}
    for category in hours_by_category:
        category_sessions = [s for s in sessions if _activity_category(s["media_type"]) == category]
        hours_by_category[category] = _session_hours(category_sessions)

    recently_added = conn.execute(
        """
        SELECT media.id, media.title, media_collections.added_at FROM media
        JOIN media_collections ON media_collections.media_id = media.id
        WHERE media_collections.collection_id = ?
        ORDER BY media_collections.added_at DESC LIMIT 10
        """,
        (collection_id,),
    ).fetchall()

    return {
        "collection_id": collection_id,
        "media_count": len(media_rows),
        "average_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
        "favorite_count": sum(1 for row in media_rows if row["favorite"]),
        "completion_rate": round(completed / len(media_rows), 3),
        "watch_time_hours": hours_by_category["watch"],
        "listening_time_hours": hours_by_category["listen"],
        "learning_time_hours": hours_by_category["learn"],
        "recently_added": [dict(row) for row in recently_added],
    }


# ---------------------------------------------------------------------
# Tag Insights (Part 12: TAG INSIGHTS)
# ---------------------------------------------------------------------

def get_tag_insights(conn: sqlite3.Connection, tag_id: int) -> dict:
    tag = conn.execute("SELECT * FROM tags WHERE id = ?", (tag_id,)).fetchone()
    if tag is None:
        raise ValueError(f"No such tag: {tag_id}")

    tagged_media_ids = [
        row["media_id"] for row in conn.execute("SELECT media_id FROM media_tags WHERE tag_id = ?", (tag_id,)).fetchall()
    ]
    if not tagged_media_ids:
        return {
            "tag_id": tag_id, "name": tag["name"], "usage_count": 0, "related_tags": [],
            "associated_collections": [], "average_rating": None, "associated_genres": [],
        }
    placeholders = ",".join("?" * len(tagged_media_ids))

    related_tags = [
        dict(row)
        for row in conn.execute(
            f"""
            SELECT tags.id, tags.name, COUNT(*) AS co_occurrences
            FROM media_tags
            JOIN tags ON tags.id = media_tags.tag_id
            WHERE media_tags.media_id IN ({placeholders}) AND media_tags.tag_id != ?
            GROUP BY tags.id ORDER BY co_occurrences DESC LIMIT 10
            """,
            tagged_media_ids + [tag_id],
        ).fetchall()
    ]

    associated_collections = [
        dict(row)
        for row in conn.execute(
            f"""
            SELECT collections.id, collections.name, COUNT(*) AS media_count
            FROM media_collections
            JOIN collections ON collections.id = media_collections.collection_id
            WHERE media_collections.media_id IN ({placeholders})
            GROUP BY collections.id ORDER BY media_count DESC LIMIT 10
            """,
            tagged_media_ids,
        ).fetchall()
    ]

    associated_genres = [
        dict(row)
        for row in conn.execute(
            f"""
            SELECT genres.id, genres.name, COUNT(*) AS media_count
            FROM media_genres
            JOIN genres ON genres.id = media_genres.genre_id
            WHERE media_genres.media_id IN ({placeholders})
            GROUP BY genres.id ORDER BY media_count DESC LIMIT 10
            """,
            tagged_media_ids,
        ).fetchall()
    ]

    avg_rating_row = conn.execute(
        f"SELECT AVG(current_rating) AS avg FROM media WHERE id IN ({placeholders}) AND current_rating IS NOT NULL",
        tagged_media_ids,
    ).fetchone()

    return {
        "tag_id": tag_id,
        "name": tag["name"],
        "usage_count": len(tagged_media_ids),
        "related_tags": related_tags,
        "associated_collections": associated_collections,
        "average_rating": round(avg_rating_row["avg"], 2) if avg_rating_row["avg"] is not None else None,
        "associated_genres": associated_genres,
    }


# ---------------------------------------------------------------------
# Export (Part 12: EXPORT — "Allow exporting reports... Markdown, CSV,
# JSON... Exports remain completely offline.")
# ---------------------------------------------------------------------

REPORT_SCOPES = {"media_profile", "library", "collection", "tag"}
REPORT_FORMATS = {"markdown", "csv", "json"}

_REPORT_TITLES = {
    "media_profile": "Media Profile",
    "library": "Library Insights",
    "collection": "Collection Insights",
    "tag": "Tag Insights",
}


def _get_report_data(conn: sqlite3.Connection, scope: str, target_id: int | None) -> dict:
    if scope == "media_profile":
        if target_id is None:
            raise ValueError("media_profile report requires target_id")
        return get_media_profile(conn, target_id)
    if scope == "library":
        return get_library_insights(conn)
    if scope == "collection":
        if target_id is None:
            raise ValueError("collection report requires target_id")
        return get_collection_insights(conn, target_id)
    if scope == "tag":
        if target_id is None:
            raise ValueError("tag report requires target_id")
        return get_tag_insights(conn, target_id)
    raise ValueError(f"Unknown report scope: {scope!r}. Expected one of {sorted(REPORT_SCOPES)}")


def _render_report_markdown(title: str, data: dict) -> str:
    lines = [f"# {title}", ""]
    for key, value in data.items():
        label = key.replace("_", " ").title()
        if isinstance(value, list):
            lines.append(f"## {label} ({len(value)})")
            for item in value:
                lines.append(f"- {item}")
            lines.append("")
        else:
            lines.append(f"- **{label}:** {value}")
    return "\n".join(lines) + "\n"


def _render_report_csv(data: dict) -> str:
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["metric", "value"])
    for key, value in data.items():
        if isinstance(value, list):
            writer.writerow([key, f"{len(value)} item(s) — see the JSON or Markdown export for detail"])
        else:
            writer.writerow([key, value])
    return buffer.getvalue()


def export_insights_report(
    conn: sqlite3.Connection, scope: str, target_id: int | None = None, format: str = "markdown"
) -> str:
    """Render one of the Insights Engine's views as a standalone,
    offline-readable report. CSV intentionally flattens list-valued
    fields (rating history, recent activity, ...) to a count — a
    spreadsheet row isn't the right shape for nested detail; use
    `format="json"` when the detail itself is what's wanted."""
    if format not in REPORT_FORMATS:
        raise ValueError(f"Unknown export format: {format!r}. Expected one of {sorted(REPORT_FORMATS)}")

    data = _get_report_data(conn, scope, target_id)

    if format == "json":
        import json

        return json.dumps(data, indent=2, default=str)
    if format == "csv":
        return _render_report_csv(data)
    return _render_report_markdown(_REPORT_TITLES[scope], data)


def export_insights_report_to_file(
    conn: sqlite3.Connection,
    scope: str,
    target_path: str,
    target_id: int | None = None,
    format: str = "markdown",
) -> str:
    from pathlib import Path

    content = export_insights_report(conn, scope, target_id=target_id, format=format)
    path = Path(target_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return str(path)
