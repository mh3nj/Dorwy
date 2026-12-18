"""Export (Part 7: EXPORT — "The exported files should remain readable
without Dorwy."). Markdown and plain text only; PDF is explicitly
marked "(future)" in the spec, so it stays out for now.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from dorwy.journal.service import list_journal_entries
from dorwy.notes.service import list_notes
from dorwy.quotes.service import list_quotes

FORMATS = {"markdown", "plain_text"}


def export_media_knowledge(conn: sqlite3.Connection, media_id: int, format: str = "markdown") -> str:
    """Render everything personal about a media item — notes, journal
    entries, memories, quotes — into one self-contained document."""
    if format not in FORMATS:
        raise ValueError(f"Unknown export format: {format!r}. Expected one of {sorted(FORMATS)}")

    media = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
    if media is None:
        raise ValueError(f"No such media item: {media_id}")

    notes = list_notes(conn, media_id)
    all_entries = list_journal_entries(conn, media_id)
    journal_entries = [entry for entry in all_entries if entry["entry_type"] == "journal"]
    memories = [entry for entry in all_entries if entry["entry_type"] == "memory"]
    quotes = list_quotes(conn, media_id)

    renderer = _render_markdown if format == "markdown" else _render_plain_text
    return renderer(dict(media), notes, journal_entries, memories, quotes)


def export_media_knowledge_to_file(
    conn: sqlite3.Connection, media_id: int, target_path: str | Path, format: str = "markdown"
) -> str:
    content = export_media_knowledge(conn, media_id, format=format)
    path = Path(target_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return str(path)


def _render_markdown(media: dict, notes, journal_entries, memories, quotes) -> str:
    lines = [f"# {media['title']}", ""]
    if media.get("release_date"):
        lines += [f"*{media['release_date']}*", ""]

    if journal_entries:
        lines += ["## Journal", ""]
        for entry in journal_entries:
            heading = entry["title"] or entry["entry_date"] or "Entry"
            lines.append(f"### {heading}")
            if entry["mood"]:
                lines.append(f"*Mood: {entry['mood']}*")
            lines += ["", entry["content"], ""]

    if memories:
        lines += ["## Memories", ""]
        for memory in memories:
            if memory["title"]:
                lines.append(f"### {memory['title']}")
            lines += [memory["content"], ""]

    if quotes:
        lines += ["## Quotes", ""]
        for quote in quotes:
            attribution = f" — {quote['speaker']}" if quote["speaker"] else ""
            lines.append(f"> {quote['quote_text']}{attribution}")
            if quote["personal_thoughts"]:
                lines += ["", quote["personal_thoughts"]]
            lines.append("")

    if notes:
        lines += ["## Notes", ""]
        for note in notes:
            lines.append(f"{'  ' * note['depth']}- {note['markdown_content']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _render_plain_text(media: dict, notes, journal_entries, memories, quotes) -> str:
    lines = [media["title"], "=" * len(media["title"]), ""]

    if journal_entries:
        lines += ["JOURNAL", "-------"]
        for entry in journal_entries:
            lines += [entry["title"] or entry["entry_date"] or "Entry", entry["content"], ""]

    if memories:
        lines += ["MEMORIES", "--------"]
        for memory in memories:
            lines += [memory["content"], ""]

    if quotes:
        lines += ["QUOTES", "------"]
        for quote in quotes:
            attribution = f" - {quote['speaker']}" if quote["speaker"] else ""
            lines.append(f'"{quote["quote_text"]}"{attribution}')
        lines.append("")

    if notes:
        lines += ["NOTES", "-----"]
        for note in notes:
            lines.append(f"{'  ' * note['depth']}- {note['markdown_content']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
