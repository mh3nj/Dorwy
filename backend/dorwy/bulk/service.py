"""Bulk actions over a multi-selection (Part 10: MULTI-SELECTION, BULK
ACTIONS — "Add Tag, Remove Tag, Move Collection, Export, Archive, Pin,
Favorite, Create Snapshot, Verify Metadata... Everything should be
efficient.").

Each function loops the existing single-item service call rather than
writing new bulk-specific SQL — those functions already handle history,
notifications and (for tag/favorite/pin/collection changes) automation
dispatch correctly for one item, and a bulk action is honestly just
"the same thing, N times." What this module adds is doing that in one
transaction and reporting per-item success/failure instead of letting
one bad id abort the whole batch.
"""

from __future__ import annotations

import sqlite3

from dorwy.collections import service as collections_service
from dorwy.library import service as library_service
from dorwy.metadata import integrity as integrity_service
from dorwy.snapshots import service as snapshots_service
from dorwy.tags import service as tags_service


def _run_for_each(conn: sqlite3.Connection, media_ids: list[int], action) -> dict:
    succeeded: list[int] = []
    failed: list[dict] = []
    with conn:
        for media_id in media_ids:
            try:
                action(media_id)
                succeeded.append(media_id)
            except Exception as exc:  # noqa: BLE001 - one bad id must not abort the batch
                failed.append({"media_id": media_id, "error": str(exc)})
    return {"succeeded": succeeded, "failed": failed}


def bulk_add_tag(conn: sqlite3.Connection, media_ids: list[int], tag_name: str) -> dict:
    return _run_for_each(conn, media_ids, lambda mid: tags_service.tag_media(conn, mid, tag_name))


def bulk_remove_tag(conn: sqlite3.Connection, media_ids: list[int], tag_name: str) -> dict:
    return _run_for_each(conn, media_ids, lambda mid: tags_service.untag_media(conn, mid, tag_name))


def bulk_set_favorite(conn: sqlite3.Connection, media_ids: list[int], value: bool) -> dict:
    return _run_for_each(conn, media_ids, lambda mid: library_service.set_favorite(conn, mid, value))


def bulk_set_pinned(conn: sqlite3.Connection, media_ids: list[int], value: bool) -> dict:
    return _run_for_each(conn, media_ids, lambda mid: library_service.set_pinned(conn, mid, value))


def bulk_set_archived(conn: sqlite3.Connection, media_ids: list[int], value: bool) -> dict:
    return _run_for_each(conn, media_ids, lambda mid: library_service.set_archived(conn, mid, value))


def bulk_add_to_collection(conn: sqlite3.Connection, media_ids: list[int], collection_id: int) -> dict:
    return _run_for_each(
        conn, media_ids, lambda mid: collections_service.add_media_to_collection(conn, mid, collection_id)
    )


def bulk_create_snapshot(conn: sqlite3.Connection, media_ids: list[int], label: str | None = None) -> dict:
    return _run_for_each(
        conn,
        media_ids,
        lambda mid: snapshots_service.create_snapshot(conn, mid, snapshot_type="manual", label=label),
    )


def bulk_verify_metadata(conn: sqlite3.Connection, media_ids: list[int]) -> dict:
    """Not a per-item loop like the others — `verify_media_files` always
    checks the whole library in one pass (it has to, to also notice
    files that *recovered*), so this just runs that and reports the
    slice of its result relevant to the current selection."""
    wanted = set(media_ids)
    full_report = integrity_service.verify_media_files(conn)
    return {
        "checked": full_report["checked"],
        "newly_missing_media_ids": [mid for mid in full_report["newly_missing_media_ids"] if mid in wanted],
        "recovered_media_ids": [mid for mid in full_report["recovered_media_ids"] if mid in wanted],
    }
