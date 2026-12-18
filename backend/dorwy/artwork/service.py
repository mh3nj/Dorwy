"""Local artwork management (Part 6: ARTWORK ENGINE, CUSTOM ARTWORK,
MULTIPLE ARTWORKS, GALLERY, THUMBNAIL ENGINE, ARTWORK CACHE).

Every artwork file the user adds is *copied* into the library's own
``assets/`` folder — unlike the source media files the scanner
references, artwork the user supplies becomes Dorwy's own data (Part
2: "Store images as normal files... Store only references inside the
database"). The original the user picked stays exactly where it was;
Dorwy's copy survives even if that original later moves or is deleted.

Thumbnails are generated into a cache folder, never touch the
original artwork, and can always be regenerated from it — deleting the
cache must never lose anything (Part 2: CACHE, Part 6: ARTWORK CACHE).
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
import time
from pathlib import Path

from dorwy.metadata import service as metadata_service

try:
    from PIL import Image
except ImportError:  # pragma: no cover - Pillow is a soft dependency
    Image = None

ARTWORK_TYPES = {"poster", "backdrop", "logo", "artist_image", "album_cover"}

# Part 2's example artwork folders, mapped from our artwork_type values.
_TYPE_FOLDERS = {
    "poster": "covers",
    "backdrop": "backdrops",
    "logo": "covers",
    "artist_image": "artists",
    "album_cover": "albums",
}

# media columns that cache the current favorite for a slot, mirroring
# `current_rating`'s cached-snapshot pattern. album_cover also feeds
# poster_path: cards and the detail header read that column, and an
# album with embedded cover art should show it everywhere a poster
# would show — not only inside the artwork panel.
_CACHED_COLUMNS = {
    "poster": "poster_path",
    "backdrop": "backdrop_path",
    "album_cover": "poster_path",
}


def _require_known_type(artwork_type: str) -> None:
    if artwork_type not in ARTWORK_TYPES:
        raise ValueError(f"Unknown artwork type: {artwork_type!r}. Expected one of {sorted(ARTWORK_TYPES)}")


def _copy_into(assets_dir: str | Path, subfolder: str, media_id: int, source_path: str | Path) -> Path:
    source = Path(source_path)
    if not source.is_file():
        raise FileNotFoundError(f"No such file: {source}")

    target_dir = Path(assets_dir) / subfolder
    target_dir.mkdir(parents=True, exist_ok=True)

    # Timestamp keeps repeated imports of the same media_id from
    # colliding without needing a database round-trip first.
    target_name = f"{media_id}_{int(time.time() * 1000)}{source.suffix.lower()}"
    target_path = target_dir / target_name
    shutil.copyfile(source, target_path)
    return target_path


def add_artwork(
    conn: sqlite3.Connection,
    assets_dir: str | Path,
    media_id: int,
    artwork_type: str,
    source_path: str | Path,
    source: str = "user",
    set_as_favorite: bool = True,
) -> dict:
    """Copy an image in as a new artwork slot entry, optionally making it the active one."""
    _require_known_type(artwork_type)

    media_row = conn.execute("SELECT id FROM media WHERE id = ?", (media_id,)).fetchone()
    if media_row is None:
        raise ValueError(f"No such media item: {media_id}")

    target_path = _copy_into(assets_dir, _TYPE_FOLDERS[artwork_type], media_id, source_path)

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO media_artwork (media_id, artwork_type, path, source)
            VALUES (?, ?, ?, ?)
            """,
            (media_id, artwork_type, str(target_path), source),
        )
        artwork_id = cursor.lastrowid

    if set_as_favorite:
        set_favorite_artwork(conn, media_id, artwork_id)

    row = conn.execute("SELECT * FROM media_artwork WHERE id = ?", (artwork_id,)).fetchone()
    return dict(row)


def list_artwork(conn: sqlite3.Connection, media_id: int, artwork_type: str | None = None) -> list[dict]:
    if artwork_type is not None:
        _require_known_type(artwork_type)
        rows = conn.execute(
            "SELECT * FROM media_artwork WHERE media_id = ? AND artwork_type = ? ORDER BY added_at",
            (media_id, artwork_type),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM media_artwork WHERE media_id = ? ORDER BY artwork_type, added_at",
            (media_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def set_favorite_artwork(conn: sqlite3.Connection, media_id: int, artwork_id: int) -> dict:
    """Mark one artwork row as the active one for its slot (Part 6: "Users choose which one is active")."""
    target = conn.execute(
        "SELECT * FROM media_artwork WHERE id = ? AND media_id = ?", (artwork_id, media_id)
    ).fetchone()
    if target is None:
        raise ValueError(f"No such artwork {artwork_id} for media {media_id}")

    artwork_type = target["artwork_type"]

    with conn:
        conn.execute(
            "UPDATE media_artwork SET is_favorite = 0 WHERE media_id = ? AND artwork_type = ?",
            (media_id, artwork_type),
        )
        conn.execute("UPDATE media_artwork SET is_favorite = 1 WHERE id = ?", (artwork_id,))

    cached_column = _CACHED_COLUMNS.get(artwork_type)
    if cached_column is not None:
        if target["source"] == "user":
            metadata_service.set_field_from_user(conn, media_id, cached_column, target["path"])
        else:
            metadata_service.set_field_guess(
                conn, media_id, cached_column, target["path"], owner=target["source"], confidence="imported"
            )

    return dict(conn.execute("SELECT * FROM media_artwork WHERE id = ?", (artwork_id,)).fetchone())


def remove_artwork(conn: sqlite3.Connection, artwork_id: int, delete_file: bool = True) -> None:
    """Remove one artwork entry (Part 6: "Remove"). If it was the active one, the
    next-oldest remaining artwork of the same slot (if any) is promoted, matching
    "Restore Imported" falling back onto whatever's left."""
    row = conn.execute("SELECT * FROM media_artwork WHERE id = ?", (artwork_id,)).fetchone()
    if row is None:
        return

    with conn:
        conn.execute("DELETE FROM media_artwork WHERE id = ?", (artwork_id,))

    if delete_file:
        Path(row["path"]).unlink(missing_ok=True)

    cached_column = _CACHED_COLUMNS.get(row["artwork_type"])
    if row["is_favorite"] and cached_column is not None:
        remaining = conn.execute(
            """
            SELECT id FROM media_artwork
            WHERE media_id = ? AND artwork_type = ?
            ORDER BY added_at DESC, id DESC LIMIT 1
            """,
            (row["media_id"], row["artwork_type"]),
        ).fetchone()
        if remaining is not None:
            set_favorite_artwork(conn, row["media_id"], remaining["id"])
        else:
            metadata_service.set_field_from_user(conn, row["media_id"], cached_column, None)


def add_gallery_image(
    conn: sqlite3.Connection,
    assets_dir: str | Path,
    media_id: int,
    source_path: str | Path,
    caption: str | None = None,
    note: str | None = None,
    timestamp_seconds: int | None = None,
) -> dict:
    """A gallery image with a `timestamp_seconds` is what Part 7 calls a
    Screenshot — same table, since the only real difference is which
    optional fields get filled in, not a different kind of object."""
    media_row = conn.execute("SELECT id FROM media WHERE id = ?", (media_id,)).fetchone()
    if media_row is None:
        raise ValueError(f"No such media item: {media_id}")

    target_path = _copy_into(assets_dir, "gallery", media_id, source_path)

    next_order = conn.execute(
        "SELECT COALESCE(MAX(sort_order), -1) + 1 FROM gallery_images WHERE media_id = ?",
        (media_id,),
    ).fetchone()[0]

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO gallery_images (media_id, path, caption, note, sort_order, timestamp_seconds)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (media_id, str(target_path), caption, note, next_order, timestamp_seconds),
        )

    row = conn.execute("SELECT * FROM gallery_images WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def list_gallery(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM gallery_images WHERE media_id = ? ORDER BY sort_order",
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def remove_gallery_image(conn: sqlite3.Connection, gallery_image_id: int, delete_file: bool = True) -> None:
    row = conn.execute("SELECT * FROM gallery_images WHERE id = ?", (gallery_image_id,)).fetchone()
    if row is None:
        return
    with conn:
        conn.execute("DELETE FROM gallery_images WHERE id = ?", (gallery_image_id,))
    if delete_file:
        Path(row["path"]).unlink(missing_ok=True)


def toggle_gallery_favorite(conn: sqlite3.Connection, gallery_image_id: int) -> dict:
    row = conn.execute("SELECT favorite FROM gallery_images WHERE id = ?", (gallery_image_id,)).fetchone()
    if row is None:
        raise ValueError(f"No such gallery image: {gallery_image_id}")
    with conn:
        conn.execute(
            "UPDATE gallery_images SET favorite = ? WHERE id = ?",
            (0 if row["favorite"] else 1, gallery_image_id),
        )
    return dict(conn.execute("SELECT * FROM gallery_images WHERE id = ?", (gallery_image_id,)).fetchone())


def generate_thumbnail(cache_dir: str | Path, source_path: str | Path, max_size: int = 320, force: bool = False) -> str:
    """Generate (or reuse) a thumbnail for ``source_path``, sized to fit within
    ``max_size`` x ``max_size``. Idempotent: calling this again for the same
    source and size reuses the cached file unless ``force`` is set — this is
    what "Allow thumbnail regeneration" means in practice."""
    if Image is None:  # pragma: no cover - exercised only when Pillow is missing
        raise RuntimeError("Pillow is required for thumbnail generation but is not installed")

    source = Path(source_path)
    if not source.is_file():
        raise FileNotFoundError(f"No such file: {source}")

    thumb_dir = Path(cache_dir) / "thumbnails"
    thumb_dir.mkdir(parents=True, exist_ok=True)

    # Deterministic name from the source path + size, so re-requesting the
    # same thumbnail is a cache hit rather than a fresh render. This has to
    # be a *stable* hash: `cli.py` is invoked as a fresh subprocess per
    # call (see `python_bridge.rs`), and Python's built-in `hash()` is
    # randomized per-process (PYTHONHASHSEED) for strings — it would give
    # a different digest for the same path on every single call, silently
    # defeating the cache. sha256 is stable across processes and runs.
    cache_key = f"{source.resolve()}::{max_size}"
    digest = hashlib.sha256(cache_key.encode("utf-8")).hexdigest()[:24]
    thumb_path = thumb_dir / f"{digest}.png"

    if thumb_path.exists() and not force:
        return str(thumb_path)

    with Image.open(source) as img:
        img = img.convert("RGB")
        img.thumbnail((max_size, max_size))
        img.save(thumb_path, format="PNG")

    return str(thumb_path)


def generate_thumbnails_batch(
    cache_dir: str | Path, source_paths: list[str], max_size: int = 320
) -> dict[str, str]:
    """Resolve thumbnails for many source paths in one call.

    A library grid can easily show a hundred posters at once. Since
    every command is a fresh `python3 -m dorwy.cli` subprocess (Part 2:
    "Tauri Commands whenever practical" — see `python_bridge.rs`),
    resolving those one image at a time would mean a hundred process
    spawns just to paint one screen. This does the same work — reusing
    already-cached thumbnails, generating whatever's missing — inside a
    single process instead.

    One bad source path (missing file, unreadable image) is skipped
    rather than failing the whole batch (Part 2: "Failures should never
    crash the application... Broken image? Continue working") — it's
    simply absent from the returned mapping, and callers fall back to
    the full-size image for that one item.
    """
    results: dict[str, str] = {}
    for source_path in source_paths:
        try:
            results[source_path] = generate_thumbnail(cache_dir, source_path, max_size=max_size)
        except (FileNotFoundError, OSError):
            continue
    return results
