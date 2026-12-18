"""Letterboxd import (Part 17: migrating from other tools).

Picked over Plex/Jellyfin/Kodi because those are media *servers* —
they answer "what files exist," which Dorwy's own folder scanner
(`library/scanner.py`) already does natively, so importing from one
would mostly duplicate work Dorwy already does for itself. Letterboxd's
export is the opposite shape entirely: years of *relationship-to-media*
data (ratings, a watch diary, reviews, likes, a watchlist) with no
files attached at all — exactly what Dorwy's own data model (ratings,
watch_history, journal_entries, favorite, collections) already exists
to hold, and exactly the kind of history a generic file scanner could
never reconstruct on its own. "Support migration from other media
managers" in general was always unbounded (see docs/ARCHITECTURE.md);
a specific, concrete Letterboxd importer is what "buildable once you
say which one" turns into.

Export format: Letterboxd's own Settings -> Export Data produces a
`.zip` (an already-unzipped folder works too) containing some subset
of these CSVs — every one is optional, and Letterboxd lets a person
export any subset, so whatever's missing here is silently skipped
rather than treated as an error:

  ratings.csv     Date, Name, Year, Letterboxd URI, Rating (0.5-5.0 stars)
                  — one row per rated film, "Date" is when it was rated.
  diary.csv       same columns + Rewatch, Tags, "Watched Date" — one row
                  per logged viewing (can be several per film, for
                  rewatches). The primary watch-history source when present.
  watched.csv     Date, Name, Year, Letterboxd URI — every film ever marked
                  watched, including ones with no diary entry. Only used
                  as a fallback for watch history when diary.csv is absent
                  from the export, since diary.csv is the richer source.
  reviews.csv     same as diary.csv + Review (free text) — becomes a
                  Dorwy journal entry.
  watchlist.csv   Date, Name, Year, Letterboxd URI — want-to-watch, not
                  yet seen. Added to a "Letterboxd Watchlist" collection,
                  never treated as a watch.
  likes/films.csv Date, Name, Year, Letterboxd URI — liked films, mapped
                  to Dorwy's `favorite` flag.

Matching: by (title, year) against existing `media` rows, case-
insensitive, using the same `substr(release_date, 1, 4)` year
convention `automation/service.py` already uses elsewhere. Unmatched
films get a new, file-less `media` row — Part 2's data model never
required a `media_files` row to exist (that's a separate table,
zero-to-many), so this is a legitimate way to log something you don't
own a copy of, not a workaround. Every summary this module returns
lists newly-created titles by name, precisely so a preview never reads
as "silently merged into the wrong thing."

Timestamps: ratings and watch sessions are backdated to their real
Letterboxd date via `ratings.add_rating(rated_at=...)` and
`watch_history.record_watch_session(occurred_at=...)` — both added
specifically for this (see their own docstrings) — so a decade of
imported history doesn't make every single item look like it happened
on import day, which would actively corrupt `notifications.
list_anniversaries`. Reviews get the same treatment for free, since
`journal.add_journal_entry` already accepted a real `entry_date`
before this module existed.

**One deliberate exception, stated plainly rather than left silent:**
likes/favorites are imported via the ordinary `library.set_favorite`,
which stamps its `history` row with "now," not the like's real date.
Threading the same backdating support through `set_favorite`'s shared
`_set_boolean_field` helper (also used by pinned/archived/hidden)
would touch more shared surface for a much smaller payoff — "liked"
is a simple current-state flag, not the kind of dated event a
"favorited N years ago" anniversary is actually valuable for the way
a rewatch anniversary is. Ratings and watch history — the two things
an import like this actually exists for — are the ones that got the
real fix.
"""

from __future__ import annotations

import csv
import io
import sqlite3
import zipfile
from pathlib import Path

from dorwy.collections.service import add_media_to_collection, create_collection
from dorwy.journal.service import add_journal_entry
from dorwy.library.service import set_favorite
from dorwy.ratings.service import add_rating
from dorwy.watch_history.service import record_watch_session

_STAR_TO_TEN = 2.0  # Letterboxd: 0.5-5.0 stars -> Dorwy's 0-10 "overall" scale

_KNOWN_FILES = ("ratings.csv", "diary.csv", "watched.csv", "reviews.csv", "watchlist.csv", "likes/films.csv")

WATCHLIST_COLLECTION_NAME = "Letterboxd Watchlist"


# ---------------------------------------------------------------------
# Reading the export
# ---------------------------------------------------------------------

def _read_export(export_path: str | Path) -> dict[str, list[dict]]:
    """Reads whichever of `_KNOWN_FILES` are actually present, from
    either a `.zip` (Letterboxd's own export format) or an
    already-extracted folder. A file that isn't in the export just
    isn't a key in the result — every function below already treats a
    missing key as "nothing to do for this part," the same way
    `portability.import_package` treats a package with no `notes` key."""
    path = Path(export_path)
    data: dict[str, list[dict]] = {}

    if path.is_file() and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            for known in _KNOWN_FILES:
                if known in names:
                    with archive.open(known) as raw:
                        data[known] = list(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig")))
    elif path.is_dir():
        for known in _KNOWN_FILES:
            candidate = path / known
            if candidate.is_file():
                with candidate.open(encoding="utf-8-sig", newline="") as fh:
                    data[known] = list(csv.DictReader(fh))
    else:
        raise ValueError(f"Not a Letterboxd export — expected a .zip file or an extracted folder: {path}")

    return data


def _parse_year(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _parse_overall_rating(value: str | None) -> float | None:
    if not value:
        return None
    try:
        stars = float(value)
    except ValueError:
        return None
    return round(stars * _STAR_TO_TEN, 1)


def _as_timestamp(date_value: str | None) -> str | None:
    """Letterboxd dates are plain `YYYY-MM-DD`; every timestamp column
    this build actually writes to (`ratings.rated_at`,
    `watch_history.started_at`, `history.created_at`) is
    `YYYY-MM-DD HH:MM:SS` — normalized to midnight rather than left in
    a different shape than every other row already in those tables."""
    if not date_value:
        return None
    return f"{date_value} 00:00:00"


# ---------------------------------------------------------------------
# Matching against the existing library
# ---------------------------------------------------------------------

def _find_media(conn: sqlite3.Connection, title: str, year: int | None) -> int | None:
    """Read-only lookup — title+year when a year is given (this is the
    normal case; matching on title alone would risk conflating, say,
    Dune (1984) with Dune (2021)), title-only when it genuinely isn't."""
    if year is not None:
        row = conn.execute(
            """
            SELECT id FROM media
            WHERE media_type = 'movie' AND lower(title) = lower(?)
              AND substr(release_date, 1, 4) = ? AND trashed_at IS NULL
            """,
            (title, str(year)),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT id FROM media WHERE media_type = 'movie' AND lower(title) = lower(?) AND trashed_at IS NULL",
            (title,),
        ).fetchone()
    return row["id"] if row else None


def _create_media_stub(conn: sqlite3.Connection, title: str, year: int | None) -> int:
    """A file-less media row for a film Letterboxd knows about that
    isn't already in this library — see this module's own docstring
    for why that's a legitimate thing to create, not a workaround."""
    with conn:
        cursor = conn.execute(
            "INSERT INTO media (media_type, title, sort_title, release_date) VALUES ('movie', ?, ?, ?)",
            (title, title.lower(), str(year) if year is not None else None),
        )
    return cursor.lastrowid  # type: ignore[return-value]


def _resolve(
    conn: sqlite3.Connection,
    title: str,
    year: int | None,
    dry_run: bool,
    created: list[dict],
    pending: set[tuple[str, int | None]],
) -> int | None:
    """Shared by every importer below: find a match, or — unless this
    is a dry run, which must not write anything — create a stub and
    record it in `created` so the summary can list exactly which
    titles are new. Returns `None` only in the dry-run "would create"
    case, where there's no real media_id yet to report against.

    `pending` exists only for that dry-run case: since nothing is
    actually written, the same not-yet-created film showing up in a
    second CSV (e.g. an unmatched title in both ratings.csv and
    diary.csv) would otherwise look "unmatched" a second time too, and
    get double-counted in the preview. In the real run this can't
    happen — the second lookup finds the stub the first call actually
    created — so `pending` only needs to track this one dry run's
    in-progress state, never the database itself.
    """
    media_id = _find_media(conn, title, year)
    if media_id is not None:
        return media_id
    if dry_run:
        key = (title.lower(), year)
        if key not in pending:
            pending.add(key)
            created.append({"title": title, "year": year})
        return None
    media_id = _create_media_stub(conn, title, year)
    created.append({"title": title, "year": year, "media_id": media_id})
    return media_id


# ---------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------

def _import_ratings(conn: sqlite3.Connection, rows: list[dict], dry_run: bool, summary: dict, pending: set) -> None:
    for row in rows:
        title = (row.get("Name") or "").strip()
        overall = _parse_overall_rating(row.get("Rating"))
        if not title or overall is None:
            summary["skipped"] += 1
            continue
        year = _parse_year(row.get("Year"))
        media_id = _resolve(conn, title, year, dry_run, summary["created_media"], pending)
        if not dry_run:
            add_rating(conn, media_id, overall=overall, rated_at=_as_timestamp(row.get("Date")))
        summary["ratings_imported"] += 1


def _import_watch_sessions(conn: sqlite3.Connection, rows: list[dict], date_field: str, dry_run: bool, summary: dict, pending: set) -> None:
    for row in rows:
        title = (row.get("Name") or "").strip()
        watched_on = _as_timestamp(row.get(date_field))
        if not title or not watched_on:
            summary["skipped"] += 1
            continue
        year = _parse_year(row.get("Year"))
        media_id = _resolve(conn, title, year, dry_run, summary["created_media"], pending)
        if not dry_run:
            record_watch_session(
                conn, media_id, started_at=watched_on, finished_at=watched_on,
                completion_percentage=100.0, player_used="Letterboxd import", occurred_at=watched_on,
            )
        summary["watch_sessions_imported"] += 1


def _import_reviews(conn: sqlite3.Connection, rows: list[dict], dry_run: bool, summary: dict, pending: set) -> None:
    for row in rows:
        title = (row.get("Name") or "").strip()
        review_text = (row.get("Review") or "").strip()
        if not title or not review_text:
            summary["skipped"] += 1
            continue
        year = _parse_year(row.get("Year"))
        media_id = _resolve(conn, title, year, dry_run, summary["created_media"], pending)
        if not dry_run:
            entry_date = row.get("Watched Date") or row.get("Date")
            add_journal_entry(
                conn, media_id, review_text, entry_type="journal",
                title="Letterboxd review", entry_date=entry_date,
            )
        summary["reviews_imported"] += 1


def _import_likes(conn: sqlite3.Connection, rows: list[dict], dry_run: bool, summary: dict, pending: set) -> None:
    for row in rows:
        title = (row.get("Name") or "").strip()
        if not title:
            summary["skipped"] += 1
            continue
        year = _parse_year(row.get("Year"))
        media_id = _resolve(conn, title, year, dry_run, summary["created_media"], pending)
        if not dry_run:
            set_favorite(conn, media_id, True)
        summary["favorites_imported"] += 1


def _import_watchlist(conn: sqlite3.Connection, rows: list[dict], dry_run: bool, summary: dict, pending: set) -> None:
    if not rows:
        return
    collection_id = None
    if not dry_run:
        existing = conn.execute(
            "SELECT id FROM collections WHERE name = ?", (WATCHLIST_COLLECTION_NAME,)
        ).fetchone()
        collection_id = existing["id"] if existing else create_collection(conn, WATCHLIST_COLLECTION_NAME)["id"]

    for row in rows:
        title = (row.get("Name") or "").strip()
        if not title:
            summary["skipped"] += 1
            continue
        year = _parse_year(row.get("Year"))
        media_id = _resolve(conn, title, year, dry_run, summary["created_media"], pending)
        if not dry_run:
            add_media_to_collection(conn, media_id, collection_id)
        summary["watchlist_added"] += 1


def _run(conn: sqlite3.Connection, export_path: str | Path, dry_run: bool) -> dict:
    data = _read_export(export_path)
    summary = {
        "ratings_imported": 0,
        "watch_sessions_imported": 0,
        "reviews_imported": 0,
        "favorites_imported": 0,
        "watchlist_added": 0,
        "skipped": 0,
        "created_media": [],
        "files_found": sorted(data.keys()),
        "dry_run": dry_run,
    }
    # Dry-run-only bookkeeping — see _resolve's own docstring for why.
    pending: set[tuple[str, int | None]] = set()

    if "ratings.csv" in data:
        _import_ratings(conn, data["ratings.csv"], dry_run, summary, pending)

    # diary.csv is the richer watch-history source (it has an explicit
    # "Watched Date" separate from when the diary entry itself was
    # logged); watched.csv only fills in when diary.csv wasn't part of
    # this export at all, so the two are never both applied — that
    # would double-count every film that appears in both.
    if "diary.csv" in data:
        _import_watch_sessions(conn, data["diary.csv"], "Watched Date", dry_run, summary, pending)
    elif "watched.csv" in data:
        _import_watch_sessions(conn, data["watched.csv"], "Date", dry_run, summary, pending)

    if "reviews.csv" in data:
        _import_reviews(conn, data["reviews.csv"], dry_run, summary, pending)

    if "likes/films.csv" in data:
        _import_likes(conn, data["likes/films.csv"], dry_run, summary, pending)

    if "watchlist.csv" in data:
        _import_watchlist(conn, data["watchlist.csv"], dry_run, summary, pending)

    summary["media_created"] = len(summary["created_media"])
    return summary


def preview_letterboxd_import(conn: sqlite3.Connection, export_path: str | Path) -> dict:
    """Dry-run: same summary shape as :func:`import_letterboxd`, zero
    writes — same "understand what will happen before it happens"
    promise Part 15's own `portability.preview_import` makes."""
    return _run(conn, export_path, dry_run=True)


def import_letterboxd(conn: sqlite3.Connection, export_path: str | Path) -> dict:
    return _run(conn, export_path, dry_run=False)
