"""Imported-root management — "which paths did I import, and how do I
undo a wrong one?"

An import scan writes its root into `import_runs` (Part 6) and every
file it found into `media_files.absolute_path` (Part 5), but until now
nothing could *undo* an import. Someone pointing at the wrong folder
had exactly one recourse: delete the whole app data directory and
start over. This module makes that a first-class, reversible action:

- **List**: every imported root (an `import_runs.source_path`), with a
  live count of media still referencing it and whether the folder
  still exists on disk.
- **Preview**: exactly which media rows a removal would trash, before
  anything happens — same philosophy as the portability engine's
  dry-run import.
- **Remove**: trash (never purge) every media item whose files *all*
  live under that root. A media item with a file *elsewhere* survives,
  so partially-overlapping folders can't take shared items down with
  them. Rows are only soft-deleted (`trashed_at`), files on disk are
  never touched, and everything is restorable from the Trash view —
  including the wrong-folder mistake itself, if the address turns out
  to have been right after all.

An import run whose media is fully gone is pruned from the log on
removal, so "recent imports" never advertises a root that holds
nothing.

**Why the path matching lives in Python, not SQL LIKE:** folder names
legitimately contain ``%`` and ``_`` (SQL wildcards) and, on Windows,
the backslash — the character everyone reaches for as LIKE's escape.
One mis-escaped pattern and ``my_movies`` quietly matches
``my_movies_extra``, or nothing at all. Instead this module reads the
(id, path) pairs once and compares normalized prefixes with
``os.path.normcase`` + ``os.path.normpath``: case-insensitive and
separator-tolerant on Windows, case-sensitive and exact on POSIX —
the same semantics the filesystem itself uses on each platform.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from dorwy.logs import service as logs_service


def _norm(path: str) -> str:
    """Normalize a path for comparison the way the OS would: Windows
    gets case-insensitive, separator-unified comparison; POSIX gets
    exact, case-sensitive comparison."""
    return os.path.normcase(os.path.normpath(path))


def _is_under(path: str, root_norm: str, root_with_sep: str) -> bool:
    """True when `path` is `root` itself or sits inside it."""
    normalized = _norm(path)
    return normalized == root_norm or normalized.startswith(root_with_sep)


def _load_file_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """One scan of `media_files` joined to the one media column the
    removal logic needs. Libraries are file-indexed, so this is at
    most a few thousand small rows — read once, partitioned in Python
    by the caller."""
    return conn.execute(
        """
        SELECT mf.media_id AS media_id, mf.absolute_path AS absolute_path, m.trashed_at AS trashed_at
        FROM media_files mf
        JOIN media m ON m.id = mf.media_id
        """
    ).fetchall()


def _partition_under_root(
    rows: list[sqlite3.Row], root: str
) -> tuple[list[int], list[int], list[int]]:
    """Split media ids relative to `root` into (under_root, shared,
    active_under_root), where *shared* means the media item has at
    least one file outside the root — those must survive a removal."""

    root_norm = _norm(root)
    root_with_sep = root_norm.rstrip("\\/") + os.sep

    under: set[int] = set()
    outside: set[int] = set()
    active_under: set[int] = set()
    for row in rows:
        if _is_under(row["absolute_path"], root_norm, root_with_sep):
            under.add(row["media_id"])
            if row["trashed_at"] is None:
                active_under.add(row["media_id"])
        else:
            outside.add(row["media_id"])
    shared = sorted(under & outside)
    return sorted(under), shared, sorted(active_under)


def list_imported_roots(conn: sqlite3.Connection) -> list[dict]:
    """Every distinct folder ever imported, alphabetical, with a live
    count of media still pointing under it. Computed from `media_files`
    (the actual source of truth about what lives where), not from the
    import runs' frozen scan-time counts."""
    rows = conn.execute(
        "SELECT DISTINCT source_path FROM import_runs ORDER BY source_path ASC"
    ).fetchall()
    file_rows = _load_file_rows(conn)

    roots: list[dict] = []
    for row in rows:
        root = row["source_path"]
        under, _shared, active = _partition_under_root(file_rows, root)
        roots.append(
            {
                "root_path": root,
                "media_count": len(active),
                "total_media_count": len(under),
                "exists_on_disk": Path(root).exists(),
            }
        )
    return roots


def preview_remove_imported_root(conn: sqlite3.Connection, root: str) -> dict:
    """Dry run for `remove_imported_root` — reads, never writes."""
    file_rows = _load_file_rows(conn)
    under, shared, _active = _partition_under_root(file_rows, root)

    items: list[dict] = []
    if under:
        placeholders = ",".join("?" for _ in under)
        title_rows = conn.execute(
            f"""
            SELECT id, title, trashed_at FROM media
            WHERE id IN ({placeholders})
            ORDER BY sort_title ASC
            LIMIT 200
            """,
            under,
        ).fetchall()
        items = [
            {"id": r["id"], "title": r["title"], "already_trashed": r["trashed_at"] is not None}
            for r in title_rows
        ]

    return {
        "root_path": root,
        "media_count": len([item for item in items if not item["already_trashed"]]),
        "total_count": len(under),
        "shared_count": len(shared),
        "items": items,
    }


def removed_root_info(conn: sqlite3.Connection, root: str) -> dict | None:
    """What an empty section needs to explain itself: was this folder
    imported and then removed, and can its items still be restored?
    Returns None when the root was never imported (so callers can skip
    rendering anything) — a removed root keeps its import_runs row
    only while some of its media is still recoverable in the Trash.
    """
    row = conn.execute(
        "SELECT source_path FROM import_runs WHERE source_path = ? LIMIT 1",
        (root,),
    ).fetchone()
    if row is None:
        return None

    file_rows = _load_file_rows(conn)
    under, _shared, active = _partition_under_root(file_rows, root)
    trashed = [media_id for media_id in under if media_id not in set(active)]
    return {
        "root_path": root,
        "trashed_media_ids": trashed,
        "restorable_count": len(trashed),
    }


def list_removed_roots(conn: sqlite3.Connection) -> list[dict]:
    """Every imported folder whose media is currently sitting in the
    Trash — the "you removed this folder" candidates a section's empty
    state checks itself against. Includes the trashed items' media
    types so the Movies section, say, only offers to restore what was
    actually a movie, and counts so the copy can be honest about size.
    """
    file_rows = _load_file_rows(conn)
    type_rows = conn.execute("SELECT id, media_type FROM media WHERE trashed_at IS NOT NULL").fetchall()
    type_by_id = {row["id"]: row["media_type"] for row in type_rows}

    run_rows = conn.execute("SELECT DISTINCT source_path FROM import_runs ORDER BY source_path ASC").fetchall()

    removed: list[dict] = []
    for row in run_rows:
        root = row["source_path"]
        under, _shared, active = _partition_under_root(file_rows, root)
        active_set = set(active)
        trashed = [media_id for media_id in under if media_id not in active_set]
        if not trashed:
            continue
        removed.append(
            {
                "root_path": root,
                "trashed_media_ids": trashed,
                "restorable_count": len(trashed),
                "media_types": sorted({type_by_id.get(mid, "unknown") for mid in trashed}),
            }
        )
    return removed


def remove_imported_root(conn: sqlite3.Connection, root: str) -> dict:
    """Undo one import: soft-delete every media item whose files *all*
    live under `root`, then prune import-run rows for that root whose
    media is now entirely gone.

    Deliberately **trash**, not purge: Part 11's soft delete exists
    precisely so "I pointed at the wrong folder" is recoverable in
    both directions — restore from Trash if the address was right
    after all, purge from Trash if it never was. Files on disk are
    never touched, matching the scanner's own "nothing is moved,
    renamed, or deleted" promise.
    """
    file_rows = _load_file_rows(conn)
    under, shared, _active = _partition_under_root(file_rows, root)
    shared_ids = set(shared)

    trashed: list[int] = []
    already_trashed = 0

    with conn:
        for media_id in under:
            if media_id in shared_ids:
                # Also registered outside the root — its other file
                # still points at something real, so it survives.
                continue
            row = conn.execute("SELECT trashed_at FROM media WHERE id = ?", (media_id,)).fetchone()
            if row is None:
                continue
            if row["trashed_at"] is not None:
                already_trashed += 1
                continue
            conn.execute(
                "UPDATE media SET trashed_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
                (media_id,),
            )
            conn.execute("INSERT INTO history (media_id, action) VALUES (?, 'trashed')", (media_id,))
            trashed.append(media_id)

        still_active_under = conn.execute(
            """
            SELECT COUNT(*) AS n
            FROM media_files mf
            JOIN media m ON m.id = mf.media_id
            WHERE m.trashed_at IS NULL
            """,
        ).fetchone()["n"]
        # Cheap exact check: any media still active whose files are all
        # under this root? (Recomputed in Python from the same rows —
        # the SQL count above is just the cheap early exit.)
        if still_active_under:
            _under, _shared, active = _partition_under_root(_load_file_rows(conn), root)
            if not active:
                conn.execute(
                    "DELETE FROM import_runs WHERE source_path = ?",
                    (root,),
                )

    logs_service.log(
        conn,
        "info",
        "library.roots",
        f"Removed imported root {root!r}: {len(trashed)} trashed, {len(shared)} shared skipped",
    )

    return {
        "root_path": root,
        "trashed_count": len(trashed),
        "trashed_media_ids": trashed,
        "already_trashed_count": already_trashed,
        "skipped_shared_count": len(shared),
    }
