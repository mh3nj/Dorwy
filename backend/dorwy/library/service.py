"""Core read/write operations on media items.

Every mutation that matters to the user also writes a row to `history`
(Part 3: HISTORY — "Every important user action should become part of a
history system... append-only").
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

# Whitelisted sort options. `order_by` ultimately gets interpolated into
# a SQL string (SQLite has no way to bind an ORDER BY column/direction
# as a parameter), so only ever accept a value we recognise here.
ALLOWED_ORDER_BY: dict[str, str] = {
    "sort_title": "sort_title ASC, id ASC",
    "title": "title ASC, id ASC",
    "release_date": "release_date DESC, id DESC",
    "imported_at": "imported_at DESC, id DESC",
    "updated_at": "updated_at DESC, id DESC",
    "current_rating": "current_rating DESC, id DESC",
}


def _row_to_dict(row: sqlite3.Row) -> dict:
    return dict(row)


def list_media(
    conn: sqlite3.Connection,
    media_type: str | None = None,
    parent_media_id: int | None = None,
    favorite_only: bool = False,
    pinned_only: bool = False,
    order_by: str = "sort_title",
    limit: int = 50,
    offset: int = 0,
    min_rating: float | None = None,
    max_rating: float | None = None,
) -> list[dict]:
    if order_by not in ALLOWED_ORDER_BY:
        raise ValueError(
            f"Unsupported order_by: {order_by!r}. Choose one of {sorted(ALLOWED_ORDER_BY)}"
        )

    clauses: list[str] = ["archived = 0", "hidden = 0", "trashed_at IS NULL"]
    params: list = []

    if media_type is not None:
        clauses.append("media_type = ?")
        params.append(media_type)
    if parent_media_id is not None:
        clauses.append("parent_media_id = ?")
        params.append(parent_media_id)
    if favorite_only:
        clauses.append("favorite = 1")
    if pinned_only:
        clauses.append("pinned = 1")
    # The paged Rankings view sorts/filterers on the cached rating
    # snapshot; min/max are inclusive bounds. An un-rated item never
    # matches a rating filter (NULL fails both comparisons).
    if min_rating is not None:
        clauses.append("current_rating IS NOT NULL AND current_rating >= ?")
        params.append(min_rating)
    if max_rating is not None:
        clauses.append("current_rating IS NOT NULL AND current_rating <= ?")
        params.append(max_rating)

    where = " AND ".join(clauses)
    order_clause = ALLOWED_ORDER_BY[order_by]
    params.extend([limit, offset])

    rows = conn.execute(
        f"""
        SELECT * FROM media
        WHERE {where}
        ORDER BY {order_clause}
        LIMIT ? OFFSET ?
        """,
        params,
    ).fetchall()
    return [_row_to_dict(row) for row in rows]


def count_media(
    conn: sqlite3.Connection,
    media_type: str | None = None,
    parent_media_id: int | None = None,
    favorite_only: bool = False,
    pinned_only: bool = False,
    min_rating: float | None = None,
    max_rating: float | None = None,
) -> int:
    """Total row count behind the same filters `list_media` applies —
    the "x of y items" a paged grid needs in its header so pagination
    can show the real total instead of the current page's length."""
    clauses: list[str] = ["archived = 0", "hidden = 0", "trashed_at IS NULL"]
    params: list = []

    if media_type is not None:
        clauses.append("media_type = ?")
        params.append(media_type)
    if parent_media_id is not None:
        clauses.append("parent_media_id = ?")
        params.append(parent_media_id)
    if favorite_only:
        clauses.append("favorite = 1")
    if pinned_only:
        clauses.append("pinned = 1")
    if min_rating is not None:
        clauses.append("current_rating IS NOT NULL AND current_rating >= ?")
        params.append(min_rating)
    if max_rating is not None:
        clauses.append("current_rating IS NOT NULL AND current_rating <= ?")
        params.append(max_rating)

    where = " AND ".join(clauses)
    row = conn.execute(f"SELECT COUNT(*) AS n FROM media WHERE {where}", params).fetchone()
    return int(row["n"])


def get_media(conn: sqlite3.Connection, media_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
    return _row_to_dict(row) if row else None


def _record_history(conn: sqlite3.Connection, media_id: int, action: str) -> None:
    conn.execute(
        "INSERT INTO history (media_id, action) VALUES (?, ?)",
        (media_id, action),
    )


def toggle_favorite(conn: sqlite3.Connection, media_id: int) -> dict:
    with conn:
        row = conn.execute("SELECT favorite FROM media WHERE id = ?", (media_id,)).fetchone()
        if row is None:
            raise ValueError(f"No such media item: {media_id}")
        new_value = 0 if row["favorite"] else 1
        conn.execute(
            "UPDATE media SET favorite = ?, updated_at = datetime('now') WHERE id = ?",
            (new_value, media_id),
        )
        _record_history(conn, media_id, "favorited" if new_value else "unfavorited")
    return get_media(conn, media_id)  # type: ignore[return-value]


def toggle_pinned(conn: sqlite3.Connection, media_id: int) -> dict:
    with conn:
        row = conn.execute("SELECT pinned FROM media WHERE id = ?", (media_id,)).fetchone()
        if row is None:
            raise ValueError(f"No such media item: {media_id}")
        new_value = 0 if row["pinned"] else 1
        conn.execute(
            "UPDATE media SET pinned = ?, updated_at = datetime('now') WHERE id = ?",
            (new_value, media_id),
        )
        _record_history(conn, media_id, "pinned" if new_value else "unpinned")
    return get_media(conn, media_id)  # type: ignore[return-value]


def _set_boolean_field(
    conn: sqlite3.Connection, media_id: int, column: str, value: bool, history_on: str, history_off: str
) -> dict:
    """Idempotent setter shared by set_favorite/set_pinned/set_archived/
    set_hidden: only writes (and only logs history) when the value is
    actually changing. Automation rules (Part 9) call these rather than
    the toggle_* functions above — a rule re-evaluating and "toggling"
    the same media item twice must never flip it back and forth."""
    with conn:
        row = conn.execute(f"SELECT {column} FROM media WHERE id = ?", (media_id,)).fetchone()
        if row is None:
            raise ValueError(f"No such media item: {media_id}")
        changed = bool(row[column]) != value
        if changed:
            conn.execute(
                f"UPDATE media SET {column} = ?, updated_at = datetime('now') WHERE id = ?",
                (1 if value else 0, media_id),
            )
            _record_history(conn, media_id, history_on if value else history_off)
    return get_media(conn, media_id)  # type: ignore[return-value]


def set_favorite(conn: sqlite3.Connection, media_id: int, value: bool) -> dict:
    return _set_boolean_field(conn, media_id, "favorite", value, "favorited", "unfavorited")


def set_pinned(conn: sqlite3.Connection, media_id: int, value: bool) -> dict:
    return _set_boolean_field(conn, media_id, "pinned", value, "pinned", "unpinned")


def set_archived(conn: sqlite3.Connection, media_id: int, value: bool) -> dict:
    return _set_boolean_field(conn, media_id, "archived", value, "archived", "unarchived")


def set_hidden(conn: sqlite3.Connection, media_id: int, value: bool) -> dict:
    return _set_boolean_field(conn, media_id, "hidden", value, "hidden", "unhidden")


def set_completed(conn: sqlite3.Connection, media_id: int, completed: bool) -> dict:
    with conn:
        conn.execute(
            "UPDATE media SET completed = ?, updated_at = datetime('now') WHERE id = ?",
            (1 if completed else 0, media_id),
        )
        if completed:
            _record_history(conn, media_id, "completed")
    if completed:
        # A fresh transaction of its own — `create_snapshot` (Part 8) opens
        # one internally, and sqlite3's `with conn:` blocks don't nest.
        from dorwy.snapshots.service import maybe_create_automatic_snapshot

        maybe_create_automatic_snapshot(conn, media_id, "completed")
    return get_media(conn, media_id)  # type: ignore[return-value]


def rename_media(conn: sqlite3.Connection, media_id: int, new_title: str) -> dict:
    """Part 11: OBJECT HISTORY lists "Renamed" as something every object
    tracks — the identity system's whole premise is that this is safe:
    the media's id (and therefore every reference to it) never changes,
    only this display value does."""
    new_title = new_title.strip()
    if not new_title:
        raise ValueError("Title cannot be empty")
    with conn:
        before = conn.execute("SELECT title FROM media WHERE id = ?", (media_id,)).fetchone()
        if before is None:
            raise ValueError(f"No such media item: {media_id}")
        old_title = before["title"]
        conn.execute(
            "UPDATE media SET title = ?, sort_title = ?, updated_at = datetime('now') WHERE id = ?",
            (new_title, new_title.lower(), media_id),
        )
        if old_title != new_title:
            conn.execute(
                "INSERT INTO history (media_id, action, details_json) VALUES (?, 'renamed', ?)",
                (media_id, f'{{"from": {old_title!r}, "to": {new_title!r}}}'),
            )
    return get_media(conn, media_id)  # type: ignore[return-value]


def trash_media(conn: sqlite3.Connection, media_id: int) -> dict:
    """Part 11: SOFT DELETE — "Move objects to a recycle state. Preserve
    references whenever possible. Allow restoration." Independent of
    `hidden` (which Part 9's automation rules also set, for unrelated
    reasons) so trashing something can never be confused with, or
    undone by, something else toggling visibility."""
    with conn:
        row = conn.execute("SELECT trashed_at FROM media WHERE id = ?", (media_id,)).fetchone()
        if row is None:
            raise ValueError(f"No such media item: {media_id}")
        if row["trashed_at"] is None:
            conn.execute(
                "UPDATE media SET trashed_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
                (media_id,),
            )
            _record_history(conn, media_id, "trashed")
    return get_media(conn, media_id)  # type: ignore[return-value]


def restore_media(conn: sqlite3.Connection, media_id: int) -> dict:
    with conn:
        row = conn.execute("SELECT trashed_at FROM media WHERE id = ?", (media_id,)).fetchone()
        if row is None:
            raise ValueError(f"No such media item: {media_id}")
        if row["trashed_at"] is not None:
            conn.execute(
                "UPDATE media SET trashed_at = NULL, updated_at = datetime('now') WHERE id = ?",
                (media_id,),
            )
            _record_history(conn, media_id, "restored")
    return get_media(conn, media_id)  # type: ignore[return-value]


def list_trash(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM media WHERE trashed_at IS NOT NULL ORDER BY trashed_at DESC"
    ).fetchall()
    return [_row_to_dict(row) for row in rows]


def bulk_restore_media(conn: sqlite3.Connection, media_ids: list[int]) -> dict:
    """Restore many trashed items at once — the "I removed the wrong
    imported folder" recovery path: the section empty state offers a
    one-click restore of exactly the items that removal trashed. Same
    semantics as restore_media, just batched, with a per-id count of
    rows that were actually still trashed (already-restored ids are
    skipped, not errors)."""
    restored: list[int] = []
    with conn:
        for media_id in media_ids:
            row = conn.execute("SELECT trashed_at FROM media WHERE id = ?", (media_id,)).fetchone()
            if row is None or row["trashed_at"] is None:
                continue
            conn.execute(
                "UPDATE media SET trashed_at = NULL, updated_at = datetime('now') WHERE id = ?",
                (media_id,),
            )
            _record_history(conn, media_id, "restored")
            restored.append(media_id)
    return {"restored_count": len(restored), "restored_media_ids": restored}


def purge_trashed_media(
    conn: sqlite3.Connection,
    media_id: int,
    delete_files: bool = False,
) -> dict:
    """Permanent deletion — the moment SOFT DELETE explicitly reserves for
    the user to choose ("Users decide when permanent deletion occurs"),
    never automatic. Only allowed on something already in the trash, so
    this can't be reached by mistake from a single accidental call.

    ``delete_files`` decides scope, and the UI presents exactly this
    choice:

    - False (default): database-only. Every row and Dorwy-owned asset
      (artwork copies, thumbnails) is removed, but the media files on
      disk are left exactly where they are — re-importing the folder
      later brings the item back.
    - True: also send every tracked media file to the OS Recycle
      Bin (via send2trash when available, unlink as fallback). A real
      filesystem deletion, but still one safety net short of `rm`.
    """
    row = conn.execute("SELECT trashed_at FROM media WHERE id = ?", (media_id,)).fetchone()
    if row is None or row["trashed_at"] is None:
        raise ValueError("Only trashed media can be purged — trash it first")

    files_deleted = 0
    file_errors: list[str] = []

    if delete_files:
        file_rows = conn.execute(
            "SELECT absolute_path FROM media_files WHERE media_id = ?",
            (media_id,),
        ).fetchall()
        for file_row in file_rows:
            path = Path(file_row["absolute_path"])
            if not path.exists() and not path.is_symlink():
                continue  # already gone from disk — nothing to do
            try:
                try:
                    from send2trash import send2trash

                    send2trash(str(path))
                except ImportError:
                    path.unlink()
                files_deleted += 1
            except FileNotFoundError:
                pass  # vanished concurrently — nothing to do
            except OSError as err:
                # Read-only drive, in use, permissions... record it and
                # keep going: the database purge must not be lost to a
                # single stuck file.
                file_errors.append(f"{path}: {err}")

    with conn:
        conn.execute("DELETE FROM media WHERE id = ?", (media_id,))

    return {
        "purged": True,
        "media_id": media_id,
        "files_deleted": files_deleted,
        "file_errors": file_errors,
    }


def purge_all_trashed_media(conn: sqlite3.Connection, delete_files: bool = False) -> dict:
    """Empty the whole trash at once — same per-item semantics as
    `purge_trashed_media` (including its two scopes), just batched:

    - delete_files=False (default): every trashed item leaves the
      database and Dorwy-owned assets go with it; files on disk stay.
    - delete_files=True: tracked files are additionally sent to the OS
      Recycle Bin (via send2trash when available).

    One stuck file never blocks the rest — its error is recorded and
    the purge continues, exactly like the single-item version.
    """
    trashed_ids = [
        row["id"]
        for row in conn.execute(
            "SELECT id FROM media WHERE trashed_at IS NOT NULL ORDER BY trashed_at"
        ).fetchall()
    ]

    purged_count = 0
    files_deleted = 0
    file_errors: list[str] = []

    if not trashed_ids:
        return {
            "purged_count": 0,
            "purged_media_ids": [],
            "files_deleted": 0,
            "file_errors": [],
        }

    if delete_files:
        placeholders = ",".join("?" * len(trashed_ids)) or "NULL"
        file_rows = conn.execute(
            f"SELECT media_id, absolute_path FROM media_files WHERE media_id IN ({placeholders})",
            trashed_ids if trashed_ids else [-1],
        ).fetchall()
        for file_row in file_rows:
            path = Path(file_row["absolute_path"])
            if not path.exists() and not path.is_symlink():
                continue  # already gone from disk — nothing to do
            try:
                try:
                    from send2trash import send2trash

                    send2trash(str(path))
                except ImportError:
                    path.unlink()
                files_deleted += 1
            except FileNotFoundError:
                pass  # vanished concurrently — nothing to do
            except OSError as err:
                file_errors.append(f"{path}: {err}")

    with conn:
        if trashed_ids:
            placeholders = ",".join("?" * len(trashed_ids))
            conn.execute(f"DELETE FROM media WHERE id IN ({placeholders})", trashed_ids)
    purged_count = len(trashed_ids)

    return {
        "purged_count": purged_count,
        "purged_media_ids": trashed_ids,
        "files_deleted": files_deleted,
        "file_errors": file_errors,
    }
