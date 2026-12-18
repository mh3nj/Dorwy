"""Filesystem scanning for the Library Engine (Part 5), extended with
Part 6's offline metadata guessing and import reporting.

The scanner's job stops at *knowing about* files — it never moves,
renames, or deletes anything on disk (Part 2: MEDIA STORAGE), and it
never re-imports a file it has already seen (matched by absolute
path). Anything it infers about a file (year, episode number) is
recorded through `metadata.service` as a *guess*, never a certainty —
Part 6: "Automatic imports are suggestions. Manual edits are
decisions."

Each file is imported in its own small transaction rather than one
transaction for the whole scan, so an interrupted scan leaves every
already-processed file safely committed — Part 6: RECOVERY
("Interrupted imports should resume safely... Partially imported items
should recover automatically"). A rescan simply picks up where it left
off, since already-known files are skipped by absolute path.
"""

from __future__ import annotations

import os
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from dorwy.metadata import service as metadata_service
from dorwy.metadata.filename_parser import parse_filename
from dorwy.notifications.service import notify

VIDEO_EXTENSIONS = {".mkv", ".mp4", ".avi", ".mov", ".webm", ".m4v"}
AUDIO_EXTENSIONS = {".mp3", ".flac", ".m4a", ".ogg", ".wav", ".opus"}

_SEPARATORS_RE = re.compile(r"[._]+")
_WHITESPACE_RE = re.compile(r"\s+")

# Image extensions accepted for sidecar artwork (poster.jpg next to the
# video, cover.jpg in an album folder, "Track Name.jpg" next to its
# audio file, ...). Anything Pillow opens works; these are the ones we
# bother looking for.
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}

# Sidecar filename stems (lowercased, no extension) that map to an
# artwork slot. A file whose stem matches the media file's own stem is
# handled separately (it always wins as that item's poster).
_SIDECAR_BACKDROPS = {"backdrop", "fanart", "background"}
_SIDECAR_POSTERS = {"poster", "cover", "folder", "front", "thumb", "albumart"}

# mutagen is a soft dependency (like Pillow): when present, embedded
# cover art is extracted from audio files at import time; when absent,
# import continues without it.
try:
    import mutagen
except ImportError:  # pragma: no cover - exercised only when mutagen is missing
    mutagen = None

# media_type hints that mean "this is TV-shaped content" — an episode
# marker found in the filename is enough to refine these down to a
# concrete `tv_episode` row. Explicit, specific hints (movie, music...)
# are left alone: the person who started the scan already made that
# call, and Part 6 puts manual decisions above automatic guesses.
_TV_LIKE_HINTS = {"tv_series", "unknown"}


def clean_title_from_filename(filename: str) -> str:
    """Turn a raw filename into a reasonable display title.

    This is deliberately simple (dots/underscores -> spaces, trim the
    extension, collapse whitespace). Anything requiring judgment (year
    extraction, episode detection) lives in
    `dorwy.metadata.filename_parser` instead, so this function's
    behaviour — and the tests that pin it down — never has to change
    as the metadata engine grows.
    """
    stem = Path(filename).stem
    spaced = _SEPARATORS_RE.sub(" ", stem)
    return _WHITESPACE_RE.sub(" ", spaced).strip()


def _pick_sidecar_for(media_file: Path, images: list[Path]) -> Path | None:
    """Best sidecar image for one media file, from a folder listing.

    Priority: an image whose stem matches the media file's own stem
    ("Heat.mkv" + "Heat.jpg"), then a generic poster-style name
    (poster/cover/folder/...), then any single image left. Ambiguous
    folders (several media files, several generic images) are resolved
    one file at a time — first media file in sorted order takes the
    first image, which is deterministic without being clever.
    """
    if not images:
        return None
    stem = media_file.stem.lower()
    for image in images:
        if image.stem.lower() == stem:
            return image
    for image in images:
        if image.stem.lower() in _SIDECAR_POSTERS or image.stem.lower() in _SIDECAR_BACKDROPS:
            return image
    return images[0] if len(images) == 1 else None


def _attach_sidecar_artwork(
    conn: sqlite3.Connection,
    assets_dir: str | Path | None,
    media_id: int,
    media_file: Path,
    images: list[Path],
) -> bool:
    """Copy one sidecar image in as the item's poster (and backdrop for
    backdrop-named images). Returns True when something was attached."""
    if assets_dir is None:
        return False
    image = _pick_sidecar_for(media_file, images)
    if image is None:
        return False

    already = conn.execute(
        "SELECT 1 FROM media_artwork WHERE media_id = ? AND artwork_type = 'poster' LIMIT 1",
        (media_id,),
    ).fetchone()
    if already is not None:
        return False  # user-set artwork always wins over import guesses

    from dorwy.artwork.service import add_artwork

    artwork_type = (
        "backdrop"
        if image.stem.lower() in _SIDECAR_BACKDROPS and image.stem.lower() != media_file.stem.lower()
        else "poster"
    )
    add_artwork(
        conn,
        assets_dir,
        media_id,
        artwork_type,
        str(image),
        source="importer",
    )
    return True


def _extract_embedded_cover(
    conn: sqlite3.Connection,
    assets_dir: str | Path | None,
    media_id: int,
    audio_file: Path,
) -> bool:
    """Pull embedded cover art out of an audio file (ID3 APIC frames,
    FLAC pictures, M4A covr atoms) via mutagen, and attach it as the
    item's album_cover. Soft-fails when mutagen is missing, the file
    has no embedded art, or the format is unsupported — import itself
    must never fail over decoration."""
    if assets_dir is None or mutagen is None:
        return False

    already = conn.execute(
        "SELECT 1 FROM media_artwork WHERE media_id = ? AND artwork_type = 'album_cover' LIMIT 1",
        (media_id,),
    ).fetchone()
    if already is not None:
        return False

    try:
        from mutagen import File as MutagenFile

        audio = MutagenFile(str(audio_file), easy=False)
        if audio is None or not getattr(audio, "tags", None):
            return False

        picture_data: bytes | None = None
        # MP3: ID3 APIC frames (easy=False exposes raw frames).
        apic = audio.tags.getall("APIC") if hasattr(audio.tags, "getall") else []
        if apic and apic[0].data:
            picture_data = apic[0].data
        # FLAC / others exposing `pictures`.
        if picture_data is None and getattr(audio, "pictures", None):
            picture_data = audio.pictures[0].data
        # M4A: covr atoms are base64-ish 'raw' entries in ---- atoms.
        if picture_data is None and hasattr(audio.tags, "get"):
            cover = audio.tags.get("covr")
            if cover:
                first = cover[0]
                picture_data = bytes(first)
        if not picture_data:
            return False
    except Exception:
        # Broken tags, unsupported container, decode error — none of
        # these should fail an import (Part 2: "Broken image? Continue
        # working").
        return False

    import io
    import time

    target_dir = Path(assets_dir) / "albums"
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{media_id}_embedded_{int(time.time() * 1000)}.jpg"
    target_path.write_bytes(picture_data)

    from dorwy.artwork.service import add_artwork

    add_artwork(
        conn,
        assets_dir,
        media_id,
        "album_cover",
        str(target_path),
        source="importer",
        set_as_favorite=True,
    )
    return True


@dataclass
class ScanResult:
    scanned: int = 0
    added: int = 0
    skipped_existing: int = 0
    skipped_unsupported: int = 0
    unknown_count: int = 0
    added_media_ids: list[int] = field(default_factory=list)
    restored_count: int = 0
    restored_media_ids: list[int] = field(default_factory=list)
    artwork_count: int = 0
    import_run_id: int | None = None
    interrupted: bool = False

    def as_dict(self) -> dict:
        return {
            "scanned": self.scanned,
            "added": self.added,
            "skipped_existing": self.skipped_existing,
            "skipped_unsupported": self.skipped_unsupported,
            "unknown_count": self.unknown_count,
            "added_media_ids": self.added_media_ids,
            "restored_count": self.restored_count,
            "restored_media_ids": self.restored_media_ids,
            "artwork_count": self.artwork_count,
            "import_run_id": self.import_run_id,
            "interrupted": self.interrupted,
        }


def _extensions_for(media_type: str) -> set[str]:
    if media_type == "unknown":
        # Caller doesn't know what's in here either — look for anything
        # recognizable rather than nothing (Part 6: "Unknown media
        # should never be discarded").
        return VIDEO_EXTENSIONS | AUDIO_EXTENSIONS
    if media_type in {
        "music", "album", "single", "ep", "audiobook", "audiobook_chapter",
        "podcast", "podcast_episode",
    }:
        return AUDIO_EXTENSIONS
    return VIDEO_EXTENSIONS


def scan_folder(
    conn: sqlite3.Connection,
    root_path: str | Path,
    media_type: str = "movie",
    progress_callback: Callable[[int, int | None], str] | None = None,
    assets_dir: str | Path | None = None,
) -> ScanResult:
    """Recursively scan ``root_path`` and register any new media files.

    Each newly-discovered file becomes one `media` row plus one
    `media_files` row referencing it, one `history` row, and a set of
    guessed `field_metadata` entries (release year, episode number)
    where the filename offered a reasonably confident signal.
    Re-scanning the same folder is always safe: files already known
    (by absolute path) are counted as ``skipped_existing`` and left
    completely untouched, including any edits the user has since made
    — which is also what makes this function safely *resumable*
    without any special checkpoint bookkeeping: calling it again on the
    same folder just fast-forwards past everything already imported
    (Part 13: `jobs/runners.py` relies on exactly this).

    ``progress_callback``, if given, is called every 10 files with
    ``(scanned_so_far, total_or_None)`` and must return ``"continue"``
    to keep going — anything else stops the scan early with
    ``result.interrupted = True``, leaving `import_runs` recorded as
    unfinished (no ``finished_at``) rather than complete.
    """
    root_path = Path(root_path).resolve()
    result = ScanResult()

    if not root_path.exists():
        raise FileNotFoundError(f"Scan target does not exist: {root_path}")

    allowed_extensions = _extensions_for(media_type)

    total: int | None = None
    if progress_callback is not None:
        total = sum(
            1
            for _dirpath, _dirnames, filenames in os.walk(root_path)
            for filename in filenames
            if Path(filename).suffix.lower() in allowed_extensions
        )

    with conn:
        cursor = conn.execute(
            "INSERT INTO import_runs (source_path, media_type_hint, started_at) VALUES (?, ?, datetime('now'))",
            (str(root_path), media_type),
        )
        result.import_run_id = cursor.lastrowid

    for dirpath, _dirnames, filenames in os.walk(root_path):
        if result.interrupted:
            break

        # Sidecar artwork lives in the same folder as its media, so
        # discovery happens per-directory, before the media walk below.
        sidecar_images = sorted(
            (Path(dirpath) / name for name in filenames if Path(name).suffix.lower() in IMAGE_EXTENSIONS),
        )

        for filename in sorted(filenames):
            path = Path(dirpath) / filename
            if path.suffix.lower() not in allowed_extensions:
                result.skipped_unsupported += 1
                continue

            result.scanned += 1
            absolute_path = str(path.resolve())

            existing = conn.execute(
                """
                SELECT mf.media_id, m.trashed_at
                FROM media_files mf JOIN media m ON m.id = mf.media_id
                WHERE mf.absolute_path = ?
                """,
                (absolute_path,),
            ).fetchone()
            if existing is not None:
                media_id = existing["media_id"]
                if existing["trashed_at"] is not None:
                    # Re-importing a folder whose items were previously
                    # removed (trashed) means the user wants them back.
                    # Silently "skipping" here made the section look
                    # broken — the items existed but no view showed
                    # them. Restore instead, and reattach any sidecar
                    # artwork discovered in the same pass.
                    from dorwy.library.service import restore_media

                    restore_media(conn, media_id)
                    result.restored_count += 1
                    result.restored_media_ids.append(media_id)
                    _attach_sidecar_artwork(
                        conn, assets_dir, media_id, path, sidecar_images
                    )
                result.skipped_existing += 1
                continue

            stat = path.stat()
            title = clean_title_from_filename(filename)
            guess = parse_filename(filename)

            effective_media_type = media_type
            if guess.is_episode and media_type in _TV_LIKE_HINTS:
                effective_media_type = "tv_episode"
            if effective_media_type == "unknown":
                result.unknown_count += 1

            with conn:
                cursor = conn.execute(
                    """
                    INSERT INTO media (media_type, title, sort_title, sort_order)
                    VALUES (?, ?, ?, ?)
                    """,
                    (effective_media_type, title, title.lower(), guess.episode or 0),
                )
                media_id = cursor.lastrowid

                conn.execute(
                    """
                    INSERT INTO media_files
                        (media_id, absolute_path, relative_path, file_size, last_modified)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        media_id,
                        absolute_path,
                        str(path.resolve().relative_to(root_path)),
                        stat.st_size,
                        str(stat.st_mtime),
                    ),
                )

                conn.execute(
                    """
                    INSERT INTO history (media_id, action, details_json)
                    VALUES (?, 'added', ?)
                    """,
                    (media_id, f'{{"source": "scan", "path": {absolute_path!r}}}'),
                )

            # Artwork: sidecar images (poster.jpg / cover.jpg / a same-
            # named image next to the file) and, for audio, embedded
            # cover art. Both are best-effort guesses — user-set
            # artwork is never overwritten (checked inside the
            # attachers), and failures never fail the import.
            try:
                if _attach_sidecar_artwork(conn, assets_dir, media_id, path, sidecar_images):
                    result.artwork_count += 1
                elif path.suffix.lower() in AUDIO_EXTENSIONS:
                    if _extract_embedded_cover(conn, assets_dir, media_id, path):
                        result.artwork_count += 1
            except (FileNotFoundError, OSError, ValueError):
                pass

            # Recorded as its own step (via the metadata engine) so the
            # title carries proper confidence/ownership tracking from
            # the moment it exists, even though the value itself was
            # already written above.
            metadata_service.set_field_guess(
                conn, media_id, "title", title, owner="importer", reason="filename parse"
            )
            if guess.year is not None:
                metadata_service.set_field_guess(
                    conn,
                    media_id,
                    "release_date",
                    f"{guess.year}-01-01",
                    owner="importer",
                    reason="filename parse (year only, day/month unknown)",
                )

            result.added += 1
            result.added_media_ids.append(media_id)

            if progress_callback is not None and result.scanned % 10 == 0:
                signal = progress_callback(result.scanned, total)
                if signal != "continue":
                    result.interrupted = True
                    break

    with conn:
        if result.interrupted:
            conn.execute(
                """
                UPDATE import_runs
                SET scanned_count = ?, added_count = ?, skipped_existing_count = ?,
                    skipped_unsupported_count = ?, unknown_count = ?
                WHERE id = ?
                """,
                (
                    result.scanned,
                    result.added,
                    result.skipped_existing,
                    result.skipped_unsupported,
                    result.unknown_count,
                    result.import_run_id,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE import_runs
                SET finished_at = datetime('now'),
                    scanned_count = ?, added_count = ?, skipped_existing_count = ?,
                    skipped_unsupported_count = ?, unknown_count = ?
                WHERE id = ?
                """,
                (
                    result.scanned,
                    result.added,
                    result.skipped_existing,
                    result.skipped_unsupported,
                    result.unknown_count,
                    result.import_run_id,
                ),
            )

    if result.interrupted:
        return result

    if result.added > 0:
        notify(
            conn,
            category="import_finished",
            title="Import finished",
            body=f"{result.added} new item(s) added from {root_path.name} ({result.skipped_existing} already known)",
            priority="normal",
        )
        if result.artwork_count > 0:
            notify(
                conn,
                category="import_finished",
                title="Artwork picked up",
                body=f"{result.artwork_count} item(s) got artwork from sidecar images or embedded cover art",
                priority="low",
            )
        missing_artwork = result.added - result.artwork_count
        if missing_artwork > 0:
            notify(
                conn,
                category="artwork_missing",
                title="Artwork missing",
                body=f"{missing_artwork} newly imported item(s) have no poster yet — drop an image onto "
                "the poster panel on their detail page, or add poster.jpg next to the files",
                priority="low",
            )
    if result.unknown_count > 0:
        notify(
            conn,
            category="metadata_review",
            title="Metadata needs review",
            body=f"{result.unknown_count} item(s) from this import couldn't be classified automatically",
            priority="normal",
        )

    return result
