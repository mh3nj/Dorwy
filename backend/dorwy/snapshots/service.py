"""Snapshots (Part 8: SNAPSHOTS, SNAPSHOT TYPES, COMPARE SNAPSHOTS).

"Snapshots preserve the complete state of a media page... Snapshots
never replace history. Snapshots simply preserve milestones."

A snapshot is a full capture — rating, collections, tags, notes,
journal entries, bookmarks, favorite/pinned status, metadata,
relationships, and a timeline summary — frozen at one moment, stored
as one JSON document. It is *not* a diff and it does not depend on any
of the rows it captured still existing later; that's what makes a
snapshot from 2026 still mean something to read in 2032.
"""

from __future__ import annotations

import json
import sqlite3

from dorwy.bookmarks.service import list_bookmarks
from dorwy.collections.service import list_collections_for_media
from dorwy.journal.service import list_journal_entries
from dorwy.metadata.service import get_field_states
from dorwy.notes.service import list_notes
from dorwy.notifications.service import notify
from dorwy.ratings.service import get_latest_rating
from dorwy.relationships.service import list_genres_for_media, list_people_for_media
from dorwy.tags.service import list_tags_for_media
from dorwy.timeline.service import list_timeline

SNAPSHOT_TYPES = ("manual", "automatic")

# Fields captured verbatim from the `media` row itself.
_MEDIA_STATE_FIELDS = (
    "favorite",
    "pinned",
    "archived",
    "hidden",
    "completed",
    "current_rating",
)


def _capture_state(conn: sqlite3.Connection, media_id: int) -> dict:
    media_row = conn.execute(
        f"SELECT {', '.join(_MEDIA_STATE_FIELDS)} FROM media WHERE id = ?", (media_id,)
    ).fetchone()
    if media_row is None:
        raise ValueError(f"No such media item: {media_id}")

    timeline = list_timeline(conn, media_id, limit=10_000)

    return {
        "media_status": dict(media_row),
        "rating": get_latest_rating(conn, media_id),
        "collections": list_collections_for_media(conn, media_id),
        "tags": list_tags_for_media(conn, media_id),
        "notes": list_notes(conn, media_id),
        "journal_entries": list_journal_entries(conn, media_id),
        "bookmarks": list_bookmarks(conn, media_id),
        "metadata": get_field_states(conn, media_id),
        "people": list_people_for_media(conn, media_id),
        "genres": list_genres_for_media(conn, media_id),
        "timeline_summary": {
            "event_count": len(timeline),
            "event_type_counts": _count_by(timeline, "event_type"),
        },
    }


def _count_by(rows: list[dict], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        value = row.get(key, "unknown")
        counts[value] = counts.get(value, 0) + 1
    return counts


def create_snapshot(
    conn: sqlite3.Connection,
    media_id: int,
    snapshot_type: str = "manual",
    trigger: str | None = None,
    label: str | None = None,
) -> dict:
    if snapshot_type not in SNAPSHOT_TYPES:
        raise ValueError(f"Unknown snapshot_type: {snapshot_type!r}. Expected one of {SNAPSHOT_TYPES}")

    state = _capture_state(conn, media_id)

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO snapshots (media_id, snapshot_type, trigger, label, state_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (media_id, snapshot_type, trigger, label, json.dumps(state)),
        )
        conn.execute(
            "INSERT INTO history (media_id, action) VALUES (?, 'snapshot_created')",
            (media_id,),
        )

    row = conn.execute("SELECT * FROM snapshots WHERE id = ?", (cursor.lastrowid,)).fetchone()
    result = dict(row)
    result["state"] = state

    title_media = conn.execute("SELECT title FROM media WHERE id = ?", (media_id,)).fetchone()
    notify(
        conn,
        category="snapshot_created",
        title=f"Snapshot saved for {title_media['title'] if title_media else 'media item'}",
        body=label or trigger or "Manual snapshot",
        priority="low",
        media_id=media_id,
    )

    return result


def maybe_create_automatic_snapshot(
    conn: sqlite3.Connection, media_id: int, trigger: str
) -> dict | None:
    """Create an automatic snapshot for a recognized milestone `trigger`.

    Silently does nothing for an unrecognized trigger, so callers can
    pass whatever action name they already have without needing to
    know this module's exact vocabulary.
    """
    known_triggers = {
        "completed",
        "major_rating_change",
        "finished_series",
        "finished_course",
        "library_migration",
    }
    if trigger not in known_triggers:
        return None
    return create_snapshot(conn, media_id, snapshot_type="automatic", trigger=trigger)


def get_snapshot(conn: sqlite3.Connection, snapshot_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["state"] = json.loads(result["state_json"])
    return result


def list_snapshots(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT id, media_id, snapshot_type, trigger, label, created_at FROM snapshots "
        "WHERE media_id = ? ORDER BY created_at DESC",
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _diff_scalar(before, after):
    return None if before == after else {"before": before, "after": after}


def _diff_list_by_name(before: list[dict], after: list[dict], key: str = "name") -> dict:
    before_names = {item.get(key) for item in before}
    after_names = {item.get(key) for item in after}
    return {
        "added": sorted(after_names - before_names),
        "removed": sorted(before_names - after_names),
    }


def compare_snapshots(conn: sqlite3.Connection, snapshot_id_a: int, snapshot_id_b: int) -> dict:
    """Diff two snapshots. `a` is treated as the earlier one for labeling
    purposes only — this works regardless of which id is actually older.
    """
    snap_a = get_snapshot(conn, snapshot_id_a)
    snap_b = get_snapshot(conn, snapshot_id_b)
    if snap_a is None or snap_b is None:
        raise ValueError("Both snapshots must exist to compare them")
    if snap_a["media_id"] != snap_b["media_id"]:
        raise ValueError("Snapshots must belong to the same media item")

    state_a, state_b = snap_a["state"], snap_b["state"]

    rating_a = (state_a.get("rating") or {}).get("overall")
    rating_b = (state_b.get("rating") or {}).get("overall")

    diff = {
        "media_id": snap_a["media_id"],
        "from": {"id": snap_a["id"], "created_at": snap_a["created_at"], "label": snap_a["label"]},
        "to": {"id": snap_b["id"], "created_at": snap_b["created_at"], "label": snap_b["label"]},
        "rating_overall": _diff_scalar(rating_a, rating_b),
        "tags": _diff_list_by_name(state_a.get("tags", []), state_b.get("tags", [])),
        "collections": _diff_list_by_name(state_a.get("collections", []), state_b.get("collections", [])),
        "genres": _diff_list_by_name(state_a.get("genres", []), state_b.get("genres", [])),
        "people": _diff_list_by_name(state_a.get("people", []), state_b.get("people", [])),
        "note_count": _diff_scalar(len(state_a.get("notes", [])), len(state_b.get("notes", []))),
        "journal_entry_count": _diff_scalar(
            len(state_a.get("journal_entries", [])), len(state_b.get("journal_entries", []))
        ),
        "bookmark_count": _diff_scalar(len(state_a.get("bookmarks", [])), len(state_b.get("bookmarks", []))),
        "timeline_event_count": _diff_scalar(
            state_a.get("timeline_summary", {}).get("event_count"),
            state_b.get("timeline_summary", {}).get("event_count"),
        ),
        "favorite": _diff_scalar(
            state_a.get("media_status", {}).get("favorite"), state_b.get("media_status", {}).get("favorite")
        ),
        "completed": _diff_scalar(
            state_a.get("media_status", {}).get("completed"), state_b.get("media_status", {}).get("completed")
        ),
    }
    return diff
