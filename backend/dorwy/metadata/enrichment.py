"""Pluggable metadata enrichment adapters (local NFO / embedded audio tags + opt-in open archive).

Every automatic write goes through `metadata.service.set_field_guess` with
`owner="metadata_source"` and `confidence="imported"`, so any field locked or
verified by the user is guaranteed never to be overwritten.
"""

from __future__ import annotations

import json
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from dorwy.library import service as library_service
from dorwy.metadata import service as metadata_service
from dorwy.metadata.filename_parser import parse_filename
from dorwy.playback import service as playback_service
from dorwy.relationships import service as rel_service
from dorwy.tags import service as tags_service

try:
    import mutagen
except ImportError:  # pragma: no cover
    mutagen = None


def _apply_guess(
    conn: sqlite3.Connection,
    media_id: int,
    field_name: str,
    value,
    reason: str,
    updated_fields: list[str],
    skipped_locked: list[str],
) -> None:
    if value is None or str(value).strip() == "":
        return
    if metadata_service.is_locked(conn, media_id, field_name):
        skipped_locked.append(field_name)
        return
    res = metadata_service.set_field_guess(
        conn,
        media_id,
        field_name,
        value,
        owner="metadata_source",
        confidence="imported",
        reason=reason,
    )
    if res is not None:
        updated_fields.append(field_name)


def _find_nfo_candidate(file_path: Path) -> Path | None:
    stem_nfo = file_path.with_suffix(".nfo")
    if stem_nfo.exists():
        return stem_nfo
    for generic in ("movie.nfo", "tvshow.nfo", "album.nfo"):
        candidate = file_path.parent / generic
        if candidate.exists():
            return candidate
    return None


def _parse_nfo(nfo_path: Path) -> dict:
    tree = ET.parse(nfo_path)
    root = tree.getroot()

    def text_of(*names: str) -> str | None:
        for name in names:
            el = root.find(name)
            if el is not None and el.text and el.text.strip():
                return el.text.strip()
        return None

    release_date = text_of("premiered", "releasedate", "aired")
    if not release_date:
        year = text_of("year")
        if year and year.isdigit() and len(year) == 4:
            release_date = f"{year}-01-01"

    runtime_seconds: int | None = None
    raw_runtime = text_of("runtime")
    if raw_runtime and raw_runtime.isdigit():
        # Kodi/Emby NFO runtime is typically minutes
        runtime_seconds = int(raw_runtime) * 60

    genres = [
        el.text.strip()
        for el in root.findall("genre")
        if el.text and el.text.strip()
    ]
    tags = [
        el.text.strip()
        for el in root.findall("tag")
        if el.text and el.text.strip()
    ]
    people: list[tuple[str, str]] = []
    for director in root.findall("director"):
        if director.text and director.text.strip():
            people.append((director.text.strip(), "director"))
    for actor in root.findall("actor"):
        name_el = actor.find("name")
        if name_el is not None and name_el.text and name_el.text.strip():
            people.append((name_el.text.strip(), "actor"))

    return {
        "title": text_of("title"),
        "original_title": text_of("originaltitle"),
        "description": text_of("plot", "outline"),
        "release_date": release_date,
        "runtime_seconds": runtime_seconds,
        "country": text_of("country"),
        "language": text_of("language"),
        "genres": genres,
        "tags": tags,
        "people": people,
    }


def _extract_mutagen_metadata(audio_path: Path) -> dict:
    if mutagen is None or not audio_path.exists():
        return {}
    try:
        from mutagen import File as MutagenFile

        audio = MutagenFile(str(audio_path), easy=True)
        if audio is None:
            return {}
        info = getattr(audio, "info", None)
        runtime_seconds = int(info.length) if info and getattr(info, "length", None) else None
        tags = getattr(audio, "tags", None) or {}

        def first(key: str) -> str | None:
            val = tags.get(key)
            if isinstance(val, list) and val:
                return str(val[0]).strip()
            if isinstance(val, str) and val.strip():
                return val.strip()
            return None

        date = first("date")
        if date and len(date) == 4 and date.isdigit():
            date = f"{date}-01-01"

        genres = [str(g).strip() for g in (tags.get("genre") or []) if str(g).strip()]
        artists = [str(a).strip() for a in (tags.get("artist") or []) if str(a).strip()]
        return {
            "title": first("title"),
            "release_date": date,
            "runtime_seconds": runtime_seconds,
            "genres": genres,
            "people": [(artist, "artist") for artist in artists],
        }
    except Exception:  # noqa: BLE001
        return {}


def _lookup_open_archive(media: dict) -> dict | None:
    """Best-effort opt-in lookup against public Open Library / TVMaze APIs."""
    title = media["title"]
    mtype = media["media_type"]
    headers = {"User-Agent": "DorwyMediaArchive/0.1.0 (https://dorwy.app)"}

    try:
        if mtype in {"tv_series", "anime", "animation", "mini_series"}:
            url = f"https://api.tvmaze.com/singlesearch/shows?q={urllib.parse.quote(title)}"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=4) as resp:  # noqa: S310
                data = json.loads(resp.read().decode("utf-8"))
            summary = (data.get("summary") or "").replace("<p>", "").replace("</p>", "").replace("<b>", "").replace("</b>", "").strip()
            return {
                "title": data.get("name"),
                "description": summary or None,
                "release_date": data.get("premiered"),
                "language": data.get("language"),
                "runtime_seconds": (int(data["averageRuntime"]) * 60) if data.get("averageRuntime") else None,
                "genres": data.get("genres") or [],
            }

        # Fallback: MusicBrainz recording/release search for audio or OpenLibrary for talks/courses/books.
        if mtype in {"music", "album", "single", "ep", "audiobook"}:
            url = f"https://musicbrainz.org/ws/2/release/?query={urllib.parse.quote(title)}&limit=1&fmt=json"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=4) as resp:  # noqa: S310
                data = json.loads(resp.read().decode("utf-8"))
            releases = data.get("releases") or []
            if releases:
                rel = releases[0]
                credits = [
                    (c["artist"]["name"], "artist")
                    for c in rel.get("artist-credit", [])
                    if isinstance(c, dict) and isinstance(c.get("artist"), dict) and c["artist"].get("name")
                ]
                return {
                    "title": rel.get("title"),
                    "release_date": rel.get("date"),
                    "country": rel.get("country"),
                    "people": credits,
                }
        return None
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError):
        return None


def enrich_media_metadata(
    conn: sqlite3.Connection,
    media_id: int,
    source: str = "local",
) -> dict:
    """Enrich a media item from local sidecar NFO / tags or opt-in public archives."""
    media = library_service.get_media(conn, media_id)
    if media is None:
        raise ValueError(f"No such media item: {media_id}")

    files = playback_service.get_media_files(conn, media_id)
    updated_fields: list[str] = []
    skipped_locked: list[str] = []
    added_genres: list[str] = []
    added_tags: list[str] = []
    added_people: list[str] = []
    adapters_used: list[str] = []

    merged: dict = {
        "genres": [],
        "tags": [],
        "people": [],
    }

    if source in {"local", "auto"}:
        for file_row in files:
            fpath = Path(file_row["absolute_path"])
            nfo_path = _find_nfo_candidate(fpath)
            if nfo_path is not None:
                try:
                    parsed = _parse_nfo(nfo_path)
                    adapters_used.append("local_nfo")
                    for k in ("title", "original_title", "description", "release_date", "runtime_seconds", "country", "language"):
                        if parsed.get(k) and not merged.get(k):
                            merged[k] = parsed[k]
                    merged["genres"].extend(parsed.get("genres", []))
                    merged["tags"].extend(parsed.get("tags", []))
                    merged["people"].extend(parsed.get("people", []))
                except ET.ParseError:
                    pass

            audio_meta = _extract_mutagen_metadata(fpath)
            if audio_meta:
                adapters_used.append("audio_tags")
                for k in ("title", "release_date", "runtime_seconds"):
                    if audio_meta.get(k) and not merged.get(k):
                        merged[k] = audio_meta[k]
                merged["genres"].extend(audio_meta.get("genres", []))
                merged["people"].extend(audio_meta.get("people", []))

            fn_guess = parse_filename(fpath.name)
            if fn_guess.year and not merged.get("release_date"):
                adapters_used.append("filename_parser")
                merged["release_date"] = f"{fn_guess.year}-01-01"

    if source in {"public_archive", "auto"}:
        remote = _lookup_open_archive(media)
        if remote:
            adapters_used.append("public_archive")
            for k in ("title", "original_title", "description", "release_date", "runtime_seconds", "country", "language"):
                if remote.get(k) and not merged.get(k):
                    merged[k] = remote[k]
            merged["genres"].extend(remote.get("genres", []))
            merged["people"].extend(remote.get("people", []))

    reason = f"enrichment:{','.join(dict.fromkeys(adapters_used)) or source}"
    for field in ("title", "original_title", "description", "release_date", "runtime_seconds", "country", "language"):
        if merged.get(field) is not None:
            _apply_guess(conn, media_id, field, merged[field], reason, updated_fields, skipped_locked)

    existing_genres = {g["name"].lower() for g in rel_service.list_genres_for_media(conn, media_id)}
    for gname in dict.fromkeys(merged["genres"]):
        if gname.lower() not in existing_genres:
            rel_service.add_genre(conn, media_id, gname)
            added_genres.append(gname)
            existing_genres.add(gname.lower())

    existing_tags = {t["name"].lower() for t in tags_service.list_tags_for_media(conn, media_id)}
    for tname in dict.fromkeys(merged["tags"]):
        if tname.lower() not in existing_tags:
            tags_service.tag_media(conn, media_id, tname)
            added_tags.append(tname)
            existing_tags.add(tname.lower())

    existing_people = {
        (p["name"].lower(), (p.get("role") or "other").lower())
        for p in rel_service.list_people_for_media(conn, media_id)
    }
    for pname, role in merged["people"]:
        if (pname.lower(), role.lower()) not in existing_people:
            rel_service.add_person(conn, media_id, pname, role=role)
            added_people.append(pname)
            existing_people.add((pname.lower(), role.lower()))

    return {
        "media_id": media_id,
        "source": source,
        "adapters_used": list(dict.fromkeys(adapters_used)),
        "updated_fields": updated_fields,
        "skipped_locked_fields": skipped_locked,
        "added_genres": added_genres,
        "added_tags": added_tags,
        "added_people": added_people,
    }
