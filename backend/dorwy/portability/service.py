"""Import / Export / Archive (Part 15: IMPORT / EXPORT PHILOSOPHY,
BACKUPS, IMPORT / EXPORT, ARCHIVE MODE, EXPORT OPTIONS, IMPORT OPTIONS,
PORTABILITY, VERSIONING).

Part 15 draws a firm line between three things this codebase now has
one module for each of:

  * Backup  — Part 13's `create_backup`/`restore_backup`. Restores a
    *complete installation* byte-for-byte. Not this module.
  * Import / Export — this module. The user chooses exactly what to
    include (Part 15: "Users choose exactly what to include"); the
    result is a portable package that can be merged into a *different*
    library, not just replayed onto the same one.
  * Archive Mode — also this module (:func:`export_archive`). A
    human-readable export — Markdown, JSON, images, a folder structure
    — that stays useful with Dorwy never opened again (Part 15:
    "Knowledge should never become trapped inside Dorwy").

A package is built around media items — almost everything else in the
spec's own IMPORT / EXPORT list (notes, journal entries, bookmarks,
quotes, snapshots, ratings, tags, relationships, attachments) hangs off
a `media_id` already, so a package is a list of media items, each
carrying whichever of those sub-entity types were asked for. Collections
and automation rules are the two entities that stand on their own,
handled separately below.

Encrypted Export and Incremental Export are both marked "(future)" in
the spec itself — out of scope here for the same reason `export/service.py`
leaves PDF out: the spec already says not yet.
"""

from __future__ import annotations

import json
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from dorwy.attachments.service import add_attachment, list_attachments
from dorwy.automation.service import export_rule, import_rule
from dorwy.bookmarks.service import add_bookmark, list_bookmarks
from dorwy.collections.service import (
    add_media_to_collection,
    create_collection,
    list_collection_media,
    list_collections,
)
from dorwy.db import migrator
from dorwy.export.service import export_media_knowledge_to_file
from dorwy.identity.service import get_or_create_uuid, resolve_uuid
from dorwy.journal.service import add_journal_entry, list_journal_entries
from dorwy.library.service import get_media, list_media
from dorwy.metadata.service import get_field_states
from dorwy.notes.service import add_note, list_notes
from dorwy.quotes.service import add_quote, list_quotes
from dorwy.ratings.service import add_rating, get_rating_history
from dorwy.relationships.service import add_genre, add_person, list_genres_for_media, list_people_for_media
from dorwy.snapshots.service import create_snapshot, list_snapshots
from dorwy.tags.service import list_tags_for_media, tag_media
from dorwy.version import DORWY_VERSION

PACKAGE_FORMAT_VERSION = "1.0"

# Part 15's own IMPORT / EXPORT list, minus Themes and Health Reports
# (both already have their own export path — `themes/*.json` files and
# `health.export_health_report` — that doesn't belong inside a data
# package) and Workspaces (no `workspaces` table exists yet, the same
# gap noted throughout Parts 10-14).
SUB_ENTITY_TYPES = (
    "notes",
    "journal_entries",
    "bookmarks",
    "quotes",
    "snapshots",
    "ratings",
    "tags",
    "relationships",
    "attachments",
    "metadata",
)

MODES = ("merge", "replace", "skip_existing")

_MEDIA_BASE_FIELDS = (
    "media_type",
    "title",
    "original_title",
    "description",
    "release_date",
    "runtime_seconds",
    "language",
    "country",
    "favorite",
    "pinned",
    "completed",
)


def _require_mode(mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"Unknown import mode: {mode!r}. Expected one of {MODES}")


def _asset_relative(raw_path: str | None, assets_dir: Path | None) -> str | None:
    if not raw_path or assets_dir is None:
        return None
    source = Path(raw_path)
    try:
        relative = source.relative_to(assets_dir)
    except ValueError:
        return None
    return relative.as_posix() if source.is_file() else None


# ---------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------

def _serialize_media(conn: sqlite3.Connection, media_id: int, include: set[str], assets_dir: Path | None = None) -> dict:
    media = get_media(conn, media_id)
    if media is None:
        raise ValueError(f"No such media item: {media_id}")

    data: dict = {"uuid": get_or_create_uuid(conn, "media", media_id)}
    data.update({field: media.get(field) for field in _MEDIA_BASE_FIELDS})
    data["favorite"] = bool(data["favorite"])
    data["pinned"] = bool(data["pinned"])
    data["completed"] = bool(data["completed"])
    # Artwork is Dorwy's own copied-in data (Part 6: CUSTOM ARTWORK), not
    # just a reference — so unlike a source media file's path, it's
    # meaningful to actually carry it across libraries. Stored as a path
    # *relative to assets_dir* rather than the raw absolute path: an
    # absolute path is meaningless (and a small privacy leak of local
    # filesystem layout) on a different machine, but a relative one is
    # exactly what a bundled .zip package needs to re-attach it on import
    # (see `_relative_asset_paths` / `import_package`). Left `None` when
    # no `assets_dir` was given (e.g. `build_export_package` called
    # without a live filesystem context) or the file isn't actually
    # under it.
    data["poster_asset"] = _asset_relative(media.get("poster_path"), assets_dir)
    data["backdrop_asset"] = _asset_relative(media.get("backdrop_path"), assets_dir)

    if "notes" in include:
        data["notes"] = [
            {"markdown_content": n["markdown_content"], "timestamp_seconds": n["timestamp_seconds"],
             "parent_note_id": n["parent_note_id"]}
            for n in list_notes(conn, media_id)
        ]
    if "journal_entries" in include:
        data["journal_entries"] = [
            {
                "entry_type": e["entry_type"], "title": e["title"], "content": e["content"],
                "entry_date": e["entry_date"], "mood": e["mood"], "rating_snapshot": e["rating_snapshot"],
            }
            for e in list_journal_entries(conn, media_id)
        ]
    if "bookmarks" in include:
        data["bookmarks"] = [
            {"timestamp_seconds": b["timestamp_seconds"], "name": b["name"], "color": b["color"],
             "note": b["note"]}
            for b in list_bookmarks(conn, media_id)
        ]
    if "quotes" in include:
        data["quotes"] = [
            {"quote_text": q["quote_text"], "timestamp_seconds": q["timestamp_seconds"],
             "speaker": q["speaker"], "context": q["context"], "personal_thoughts": q["personal_thoughts"]}
            for q in list_quotes(conn, media_id)
        ]
    if "snapshots" in include:
        data["snapshots"] = [
            {"snapshot_type": s["snapshot_type"], "trigger": s["trigger"], "label": s["label"]}
            for s in list_snapshots(conn, media_id)
        ]
    if "ratings" in include:
        data["ratings"] = [
            {k: v for k, v in r.items() if k not in ("id", "media_id", "rated_at")}
            for r in get_rating_history(conn, media_id)
        ]
    if "tags" in include:
        data["tags"] = [t["name"] for t in list_tags_for_media(conn, media_id)]
    if "relationships" in include:
        data["genres"] = [g["name"] for g in list_genres_for_media(conn, media_id)]
        data["people"] = [
            {"name": p["name"], "role": p["role"], "character_name": p["character_name"]}
            for p in list_people_for_media(conn, media_id)
        ]
    if "attachments" in include:
        data["attachments"] = [
            {"path": a["path"], "name": a["name"], "attachment_type": a["attachment_type"],
             "size_bytes": a["size_bytes"]}
            for a in list_attachments(conn, media_id)
        ]
    if "metadata" in include:
        data["field_states"] = get_field_states(conn, media_id)

    return data


def build_export_package(
    conn: sqlite3.Connection,
    media_ids: list[int] | None = None,
    collection_ids: list[int] | None = None,
    automation_rule_ids: list[int] | None = None,
    include: list[str] | None = None,
    assets_dir: str | Path | None = None,
) -> dict:
    """Build a portable package as a plain dict.

    `media_ids=None` means "every non-trashed media item" (Part 15:
    "Entire Library"); an empty list means none. Same convention for
    `collection_ids`/`automation_rule_ids`. `include` narrows which
    sub-entity types are attached to each media item — defaults to all
    of :data:`SUB_ENTITY_TYPES`. `assets_dir`, when given, lets each
    media item record its poster/backdrop as an assets-relative path
    (see `_serialize_media`) — pass it whenever the package might later
    be bundled into a `.zip` via :func:`export_package_to_file`.
    """
    include_set = set(include) if include is not None else set(SUB_ENTITY_TYPES)
    unknown = include_set - set(SUB_ENTITY_TYPES)
    if unknown:
        raise ValueError(f"Unknown sub-entity type(s): {sorted(unknown)}. Expected one of {SUB_ENTITY_TYPES}")

    assets_path = Path(assets_dir) if assets_dir is not None else None

    if media_ids is None:
        rows = conn.execute("SELECT id FROM media WHERE trashed_at IS NULL ORDER BY id").fetchall()
        media_ids = [row["id"] for row in rows]

    if collection_ids is None:
        collection_ids = [c["id"] for c in list_collections(conn)]

    if automation_rule_ids is None:
        automation_rule_ids = [row["id"] for row in conn.execute("SELECT id FROM automation_rules").fetchall()]

    media_payload = [_serialize_media(conn, media_id, include_set, assets_path) for media_id in media_ids]

    collections_payload = []
    for collection_id in collection_ids:
        collection = conn.execute("SELECT * FROM collections WHERE id = ?", (collection_id,)).fetchone()
        if collection is None:
            continue
        member_uuids = [
            get_or_create_uuid(conn, "media", m["id"]) for m in list_collection_media(conn, collection_id)
        ]
        collections_payload.append(
            {
                "name": collection["name"],
                "description": collection["description"],
                "color": collection["color"],
                "icon": collection["icon"],
                "media_uuids": member_uuids,
            }
        )

    automation_payload = [export_rule(conn, rule_id) for rule_id in automation_rule_ids]

    return {
        "dorwy_export_version": PACKAGE_FORMAT_VERSION,
        # Part 17: EXPORT FORMAT VERSIONING — "Every exported file
        # should include: Export Format Version, Dorwy Version,
        # Creation Date, Schema Version." `dorwy_export_version` above
        # is the format version already checked on import
        # (`_check_version`); these two are purely informational — a
        # future Dorwy reading an old package can see exactly what
        # produced it without either field affecting whether the
        # import is allowed to proceed.
        "dorwy_version": DORWY_VERSION,
        "schema_version": max(migrator.get_applied_versions(conn), default=0),
        "exported_at": datetime.now().isoformat(),
        "included_sub_entities": sorted(include_set),
        "media": media_payload,
        "collections": collections_payload,
        "automation_rules": automation_payload,
    }


def _relative_asset_paths(package: dict, assets_dir: Path) -> list[tuple[str, Path]]:
    """(archive-relative name, absolute source path) pairs for every
    poster/backdrop this package recorded as living under `assets_dir`
    (see `_serialize_media`'s `poster_asset`/`backdrop_asset`). Only
    Dorwy's own copied-in artwork is ever bundled this way — a source
    media file, or an attachment (Part 2/Part 3: both are references
    only, never copied), never is."""
    pairs: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for item in package["media"]:
        for key in ("poster_asset", "backdrop_asset"):
            relative = item.get(key)
            if not relative or relative in seen:
                continue
            source = assets_dir / relative
            if source.is_file():
                seen.add(relative)
                pairs.append((f"assets/{relative}", source))
    return pairs


def export_package_to_file(
    conn: sqlite3.Connection,
    assets_dir: str | Path,
    destination_path: str | Path,
    media_ids: list[int] | None = None,
    collection_ids: list[int] | None = None,
    automation_rule_ids: list[int] | None = None,
    include: list[str] | None = None,
    compressed: bool = True,
) -> dict:
    package = build_export_package(
        conn, media_ids=media_ids, collection_ids=collection_ids,
        automation_rule_ids=automation_rule_ids, include=include, assets_dir=assets_dir,
    )
    destination = Path(destination_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    if not compressed:
        destination.write_text(json.dumps(package, indent=2, default=str), encoding="utf-8")
        return {"path": str(destination), "compressed": False, "media_count": len(package["media"])}

    assets_dir = Path(assets_dir)
    asset_pairs = _relative_asset_paths(package, assets_dir)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(package, indent=2, default=str))
        for archive_name, source_path in asset_pairs:
            archive.write(source_path, archive_name)

    return {
        "path": str(destination),
        "compressed": True,
        "media_count": len(package["media"]),
        "asset_count": len(asset_pairs),
    }


# ---------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------

def _resolve_within(assets_dir: Path, relative: str) -> Path | None:
    """Resolves `relative` against `assets_dir`, returning the result
    only if it actually stays inside `assets_dir` — `None` otherwise.
    Shared by two call sites with different stakes: zip-member
    extraction (`_safe_extract_target`, below) turns `None` into a
    hard failure, since writing a file is a real action worth aborting
    the whole import over; `_create_media`'s poster/backdrop-path guard
    turns `None` into "leave the field unset," since merely recording
    a path string isn't itself a write, and one untrustworthy field
    shouldn't sink an otherwise-fine import.
    """
    target = (assets_dir / relative).resolve()
    assets_dir_resolved = assets_dir.resolve()
    if assets_dir_resolved == target or assets_dir_resolved in target.parents:
        return target
    return None


def _safe_extract_target(assets_dir: Path, member_name: str) -> Path:
    """Resolves an `assets/...` zip member name to a path inside
    `assets_dir`, and refuses anything that would land outside it.

    A package's `manifest.json` is generated by `_relative_asset_paths`
    (always a real, already-verified-relative path under some prior
    `assets_dir` — see `_asset_relative`'s `Path.relative_to` check on
    export), so a well-formed Dorwy export can never contain a member
    like this. But `import_package` accepts *any* file someone points
    it at, including a hand-edited or corrupted `.zip`/manifest, or one
    from a compatible-but-adversarial tool — Part 15's whole premise is
    interoperating with packages this build didn't necessarily produce
    itself. A member name such as `assets/../../../.ssh/authorized_keys`
    (the classic "Zip Slip" pattern) would otherwise let extraction
    write outside `assets_dir` entirely. Every extraction target is
    checked against this before a single byte is written.
    """
    resolved = _resolve_within(assets_dir, member_name)
    if resolved is None:
        raise ValueError(
            f"Refusing to extract {member_name!r}: resolves outside the assets directory."
        )
    return resolved


def _safe_asset_path(assets_dir: Path | None, relative: str | None) -> Path | None:
    """Same escape check as `_safe_extract_target`, applied to a
    `poster_asset`/`backdrop_asset` value read directly out of a
    manifest — a plain, uncompressed `.json` package needs no zip at
    all, so this is a separate check, not something the extraction
    guard above alone covers."""
    if assets_dir is None or not relative:
        return None
    return _resolve_within(assets_dir, relative)


def _load_package(package_path: str | Path) -> tuple[dict, zipfile.ZipFile | None]:
    path = Path(package_path)
    if zipfile.is_zipfile(path):
        archive = zipfile.ZipFile(path)
        package = json.loads(archive.read("manifest.json"))
        return package, archive
    return json.loads(path.read_text(encoding="utf-8")), None


def _check_version(package: dict) -> None:
    version = package.get("dorwy_export_version")
    if version is None:
        raise ValueError("Not a Dorwy export package: missing 'dorwy_export_version'.")
    # Only one format version exists so far — this check exists so a
    # package from a *future*, incompatible format fails loudly instead
    # of importing garbage (Part 15: VERSIONING — "Future Dorwy versions
    # should preserve compatibility whenever practical").
    major = str(version).split(".")[0]
    current_major = PACKAGE_FORMAT_VERSION.split(".")[0]
    if major != current_major:
        raise ValueError(
            f"Package format v{version} is not compatible with this build (supports v{current_major}.x)."
        )


def _find_matching_media(conn: sqlite3.Connection, item: dict) -> int | None:
    uuid_value = item.get("uuid")
    if uuid_value:
        resolved = resolve_uuid(conn, uuid_value)
        if resolved and resolved["entity_type"] == "media":
            return resolved["entity_id"]
    row = conn.execute(
        "SELECT id FROM media WHERE media_type = ? AND title = ? AND trashed_at IS NULL",
        (item["media_type"], item["title"]),
    ).fetchone()
    return row["id"] if row else None


def _create_media(conn: sqlite3.Connection, item: dict, assets_dir: Path | None = None) -> int:
    poster_target = _safe_asset_path(assets_dir, item.get("poster_asset"))
    backdrop_target = _safe_asset_path(assets_dir, item.get("backdrop_asset"))
    poster_path = str(poster_target) if poster_target else None
    backdrop_path = str(backdrop_target) if backdrop_target else None
    with conn:
        cursor = conn.execute(
            """
            INSERT INTO media (media_type, title, original_title, sort_title, description,
                                release_date, runtime_seconds, language, country,
                                favorite, pinned, completed, poster_path, backdrop_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item["media_type"], item["title"], item.get("original_title"), item["title"].lower(),
                item.get("description"), item.get("release_date"), item.get("runtime_seconds"),
                item.get("language"), item.get("country"), 1 if item.get("favorite") else 0,
                1 if item.get("pinned") else 0, 1 if item.get("completed") else 0,
                poster_path, backdrop_path,
            ),
        )
    return cursor.lastrowid  # type: ignore[return-value]


def _fill_missing_media_fields(conn: sqlite3.Connection, media_id: int, item: dict) -> int:
    """merge/replace's non-destructive path for an already-matched
    media item: only fills columns that are currently NULL. Returns
    how many fields were actually filled."""
    current = get_media(conn, media_id)
    updates = {}
    for field in _MEDIA_BASE_FIELDS:
        if field in ("favorite", "pinned", "completed", "media_type", "title"):
            continue
        if current.get(field) in (None, "") and item.get(field) not in (None, ""):
            updates[field] = item[field]
    if updates:
        with conn:
            set_clause = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(
                f"UPDATE media SET {set_clause}, updated_at = datetime('now') WHERE id = ?",
                (*updates.values(), media_id),
            )
    return len(updates)


def _overwrite_media_fields(conn: sqlite3.Connection, media_id: int, item: dict) -> None:
    with conn:
        conn.execute(
            """
            UPDATE media SET original_title = ?, description = ?, release_date = ?, runtime_seconds = ?,
                              language = ?, country = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                item.get("original_title"), item.get("description"), item.get("release_date"),
                item.get("runtime_seconds"), item.get("language"), item.get("country"), media_id,
            ),
        )


def _import_sub_entities(conn: sqlite3.Connection, media_id: int, item: dict, dry_run: bool) -> dict:
    """Adds sub-entities from a package item onto `media_id`, deduping
    the ones where an exact repeat would just be noise (notes, quotes,
    journal entries, bookmarks, attachments — matched on their own
    defining text/path). Ratings and snapshots are treated as history,
    per Part 3/Part 8's own append-only philosophy elsewhere in this
    codebase, so every one in the package is always added — a
    duplicate rating is harmless, it's just another data point in an
    honest history. Tags/genres/people are naturally idempotent
    already (`INSERT OR IGNORE` under the hood), so they're always
    (re-)applied too.
    """
    counts = {"created": 0, "skipped": 0}

    existing_notes = {n["markdown_content"] for n in list_notes(conn, media_id)} if "notes" in item else set()
    for note in item.get("notes", []):
        if note["markdown_content"] in existing_notes:
            counts["skipped"] += 1
            continue
        if not dry_run:
            add_note(conn, media_id, note["markdown_content"], timestamp_seconds=note.get("timestamp_seconds"))
        counts["created"] += 1

    existing_quotes = {q["quote_text"] for q in list_quotes(conn, media_id)} if "quotes" in item else set()
    for quote in item.get("quotes", []):
        if quote["quote_text"] in existing_quotes:
            counts["skipped"] += 1
            continue
        if not dry_run:
            add_quote(
                conn, media_id, quote["quote_text"], timestamp_seconds=quote.get("timestamp_seconds"),
                speaker=quote.get("speaker"), context=quote.get("context"),
                personal_thoughts=quote.get("personal_thoughts"),
            )
        counts["created"] += 1

    existing_entries = (
        {(e["entry_date"], e["title"], e["content"]) for e in list_journal_entries(conn, media_id)}
        if "journal_entries" in item
        else set()
    )
    for entry in item.get("journal_entries", []):
        key = (entry.get("entry_date"), entry.get("title"), entry["content"])
        if key in existing_entries:
            counts["skipped"] += 1
            continue
        if not dry_run:
            add_journal_entry(
                conn, media_id, entry["content"], entry_type=entry.get("entry_type", "journal"),
                title=entry.get("title"), entry_date=entry.get("entry_date"), mood=entry.get("mood"),
                rating_snapshot=entry.get("rating_snapshot"),
            )
        counts["created"] += 1

    existing_bookmarks = (
        {(b["timestamp_seconds"], b["name"]) for b in list_bookmarks(conn, media_id)}
        if "bookmarks" in item
        else set()
    )
    for bookmark in item.get("bookmarks", []):
        key = (bookmark["timestamp_seconds"], bookmark.get("name"))
        if key in existing_bookmarks:
            counts["skipped"] += 1
            continue
        if not dry_run:
            add_bookmark(
                conn, media_id, bookmark["timestamp_seconds"], name=bookmark.get("name"),
                color=bookmark.get("color"), note=bookmark.get("note"),
            )
        counts["created"] += 1

    for snapshot in item.get("snapshots", []):
        if not dry_run:
            create_snapshot(
                conn, media_id, snapshot_type=snapshot.get("snapshot_type", "manual"),
                trigger=snapshot.get("trigger"), label=snapshot.get("label"),
            )
        counts["created"] += 1

    for rating in item.get("ratings", []):
        if not dry_run:
            scores = {k: v for k, v in rating.items() if k != "comment" and v is not None}
            add_rating(conn, media_id, comment=rating.get("comment"), **scores)
        counts["created"] += 1

    for tag_name in item.get("tags", []):
        if not dry_run:
            tag_media(conn, media_id, tag_name)
        counts["created"] += 1

    for genre_name in item.get("genres", []):
        if not dry_run:
            add_genre(conn, media_id, genre_name)
        counts["created"] += 1

    for person in item.get("people", []):
        if not dry_run:
            add_person(conn, media_id, person["name"], person.get("role", "cast"), person.get("character_name"))
        counts["created"] += 1

    existing_attachments = (
        {a["path"] for a in list_attachments(conn, media_id)} if "attachments" in item else set()
    )
    for attachment in item.get("attachments", []):
        if attachment["path"] in existing_attachments:
            counts["skipped"] += 1
            continue
        if not dry_run:
            add_attachment(
                conn, media_id, attachment["path"], attachment["name"],
                attachment_type=attachment.get("attachment_type", "other"),
                size_bytes=attachment.get("size_bytes"),
            )
        counts["created"] += 1

    return counts


def _plan_and_apply(
    conn: sqlite3.Connection, package: dict, mode: str, dry_run: bool, assets_dir: Path | None = None
) -> dict:
    _require_mode(mode)
    summary = {
        "media_created": 0, "media_matched": 0, "media_fields_filled": 0,
        "sub_entities_created": 0, "sub_entities_skipped": 0,
        "collections_created": 0, "collections_matched": 0,
        "automation_rules_imported": 0,
        "media_items": [],
    }

    uuid_to_local: dict[str, int] = {}

    for item in package.get("media", []):
        existing_id = _find_matching_media(conn, item)
        if existing_id is not None:
            summary["media_matched"] += 1
            entry = {"title": item["title"], "match": "existing", "media_id": existing_id}
            if mode == "skip_existing":
                entry["action"] = "skipped"
                summary["media_items"].append(entry)
                uuid_to_local[item.get("uuid", "")] = existing_id
                continue
            if mode == "replace":
                if not dry_run:
                    _overwrite_media_fields(conn, existing_id, item)
                entry["action"] = "replaced"
            else:  # merge
                filled = 0 if dry_run else _fill_missing_media_fields(conn, existing_id, item)
                summary["media_fields_filled"] += filled
                entry["action"] = "merged"
            sub_counts = _import_sub_entities(conn, existing_id, item, dry_run)
            uuid_to_local[item.get("uuid", "")] = existing_id
        else:
            entry = {"title": item["title"], "match": "new"}
            if dry_run:
                summary["media_created"] += 1
                entry["action"] = "would_create"
                sub_counts = {"created": sum(len(item.get(k, [])) for k in SUB_ENTITY_TYPES if k in item), "skipped": 0}
            else:
                new_id = _create_media(conn, item, assets_dir)
                get_or_create_uuid(conn, "media", new_id)
                summary["media_created"] += 1
                entry["action"] = "created"
                entry["media_id"] = new_id
                sub_counts = _import_sub_entities(conn, new_id, item, dry_run=False)
                uuid_to_local[item.get("uuid", "")] = new_id

        entry["sub_entities"] = sub_counts
        summary["sub_entities_created"] += sub_counts["created"]
        summary["sub_entities_skipped"] += sub_counts["skipped"]
        summary["media_items"].append(entry)

    for collection in package.get("collections", []):
        row = conn.execute("SELECT id FROM collections WHERE name = ?", (collection["name"],)).fetchone()
        if row is not None:
            summary["collections_matched"] += 1
            collection_id = row["id"]
        else:
            summary["collections_created"] += 1
            if dry_run:
                collection_id = None
            else:
                created = create_collection(
                    conn, collection["name"], description=collection.get("description"),
                    color=collection.get("color"), icon=collection.get("icon"),
                )
                collection_id = created["id"]
        if not dry_run and collection_id is not None:
            for member_uuid in collection.get("media_uuids", []):
                local_id = uuid_to_local.get(member_uuid)
                if local_id is None:
                    resolved = resolve_uuid(conn, member_uuid)
                    local_id = resolved["entity_id"] if resolved and resolved["entity_type"] == "media" else None
                if local_id is not None:
                    add_media_to_collection(conn, local_id, collection_id)

    for rule_data in package.get("automation_rules", []):
        summary["automation_rules_imported"] += 1
        if not dry_run:
            import_rule(conn, rule_data)

    return summary


def preview_import(conn: sqlite3.Connection, package_path: str | Path, mode: str = "merge") -> dict:
    """Dry-run of :func:`import_package` — same summary shape, zero
    writes (Part 15: "Users should understand exactly what will happen
    before importing")."""
    package, archive = _load_package(package_path)
    if archive is not None:
        archive.close()  # never extracted here, so nothing to keep it open for
    _check_version(package)
    summary = _plan_and_apply(conn, package, mode, dry_run=True)
    summary["dry_run"] = True
    summary["package_version"] = package["dorwy_export_version"]
    return summary


def import_package(
    conn: sqlite3.Connection,
    assets_dir: str | Path,
    package_path: str | Path,
    mode: str = "merge",
    dry_run: bool = False,
) -> dict:
    """Import a package built by :func:`export_package_to_file`.

    Bundled assets (a .zip package's `assets/...` entries) are
    extracted into `assets_dir` under the same relative layout before
    anything else runs, so any attachment path an item references
    exists locally by the time `_import_sub_entities` gets to it. A
    plain `.json` package (no bundled assets) skips this step
    entirely.
    """
    _require_mode(mode)
    package, archive = _load_package(package_path)
    _check_version(package)

    if archive is not None and not dry_run:
        assets_dir = Path(assets_dir)
        for name in archive.namelist():
            if name.startswith("assets/"):
                target = _safe_extract_target(assets_dir, name[len("assets/"):])
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(name))
    if archive is not None:
        archive.close()

    summary = _plan_and_apply(conn, package, mode, dry_run=dry_run, assets_dir=Path(assets_dir))
    summary["dry_run"] = dry_run
    summary["package_version"] = package["dorwy_export_version"]

    if not dry_run:
        with conn:
            conn.execute(
                """
                INSERT INTO portability_import_runs
                    (source_path, mode, dry_run, package_version, summary_json)
                VALUES (?, ?, 0, ?, ?)
                """,
                (str(package_path), mode, package["dorwy_export_version"], json.dumps(summary, default=str)),
            )
    return summary


def list_import_runs(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM portability_import_runs ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
    ).fetchall()
    results = []
    for row in rows:
        data = dict(row)
        data["summary"] = json.loads(data.pop("summary_json"))
        results.append(data)
    return results


# ---------------------------------------------------------------------
# Archive Mode (Part 15: ARCHIVE MODE — "Markdown, JSON, Text, Images,
# Attachments, Folder structures. Knowledge should never become trapped
# inside Dorwy.")
# ---------------------------------------------------------------------

def _safe_folder_name(title: str, media_id: int) -> str:
    cleaned = "".join(c for c in title if c.isalnum() or c in " ._-").strip() or "untitled"
    return f"{cleaned} ({media_id})"


def export_archive(
    conn: sqlite3.Connection,
    assets_dir: str | Path,
    destination_dir: str | Path,
    media_ids: list[int] | None = None,
) -> dict:
    """One folder per media item, each containing a Markdown knowledge
    file (reusing `export.service.export_media_knowledge_to_file` —
    the same renderer `MediaDetailView`'s own export panel uses) plus
    copies of its poster/backdrop/attachment files. A top-level
    `index.json` ties the folders back to their media items so the
    archive is browsable without Dorwy but still machine-readable if
    something wants to walk it programmatically later.
    """
    assets_dir = Path(assets_dir)
    destination_dir = Path(destination_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)

    if media_ids is None:
        rows = conn.execute("SELECT id FROM media WHERE trashed_at IS NULL ORDER BY id").fetchall()
        media_ids = [row["id"] for row in rows]

    index = []
    for media_id in media_ids:
        media = get_media(conn, media_id)
        if media is None:
            continue
        folder = destination_dir / _safe_folder_name(media["title"], media_id)
        folder.mkdir(parents=True, exist_ok=True)

        export_media_knowledge_to_file(conn, media_id, folder / "knowledge.md", format="markdown")

        files_copied = []
        for raw_path in (media.get("poster_path"), media.get("backdrop_path")):
            if not raw_path:
                continue
            source = Path(raw_path)
            if source.is_file():
                target = folder / source.name
                target.write_bytes(source.read_bytes())
                files_copied.append(source.name)

        for attachment in list_attachments(conn, media_id):
            source = Path(attachment["path"])
            if source.is_file():
                target = folder / "attachments" / source.name
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(source.read_bytes())
                files_copied.append(f"attachments/{source.name}")

        index.append(
            {
                "media_id": media_id,
                "title": media["title"],
                "media_type": media["media_type"],
                "folder": folder.name,
                "files": ["knowledge.md", *files_copied],
            }
        )

    (destination_dir / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    return {"destination": str(destination_dir), "media_count": len(index)}
