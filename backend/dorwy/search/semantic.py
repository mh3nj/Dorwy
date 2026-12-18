"""On-device offline hybrid semantic search and similarity engine.

Zero external LLM/API dependencies: combines TF-IDF token weighting, a
curated mood/theme concept lexicon, character 3-gram cosine similarity (for
typos and partial stems), and relationship facets (tags, genres, people,
notes, quotes) to rank conceptual queries and find similar library items.
"""

from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter

_TOKEN_RE = re.compile(r"[a-z0-9\u0600-\u06FF\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+")

# Offline mood & concept clusters for semantic recall without network calls.
_CONCEPT_CLUSTERS: tuple[set[str], ...] = (
    {"melancholy", "sad", "grief", "lonely", "solitude", "rain", "bittersweet", "sorrow", "nostalgia", "wistful"},
    {"scifi", "sci", "space", "future", "cyberpunk", "neon", "dystopia", "ai", "robot", "cosmos", "stars", "galaxy"},
    {"time", "paradox", "loop", "memory", "dream", "dreamlike", "surreal", "labyrinth", "mind", "perception"},
    {"calm", "chill", "ambient", "peaceful", "quiet", "meditative", "gentle", "slow", "minimal", "serene"},
    {"noir", "mystery", "detective", "crime", "thriller", "suspense", "shadow", "dark", "twist", "investigation"},
    {"epic", "fantasy", "myth", "adventure", "journey", "quest", "kingdom", "magic", "legend"},
    {"love", "romance", "intimacy", "heartbreak", "relationship", "passion", "affection"},
    {"history", "documentary", "science", "biography", "nature", "essay", "philosophy", "archive"},
    {"music", "jazz", "classical", "electronic", "synth", "acoustic", "concert", "soundtrack", "score", "piano"},
    {"anime", "animation", "ghibli", "handdrawn", "stopmotion", "illustrated"},
)


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _expand_tokens(tokens: list[str]) -> Counter[str]:
    counts = Counter(tokens)
    for token in tokens:
        for cluster in _CONCEPT_CLUSTERS:
            if token in cluster:
                for sibling in cluster:
                    if sibling != token:
                        counts[sibling] += 0.35
    return counts


def _char_trigrams(text: str) -> Counter[str]:
    normalized = " ".join(text.lower().split())
    cleaned = f" {normalized} "
    if len(cleaned) < 3:
        return Counter([cleaned])
    return Counter(cleaned[i : i + 3] for i in range(len(cleaned) - 2))


def _cosine(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    shared = set(a) & set(b)
    if not shared:
        return 0.0
    dot = sum(a[k] * b[k] for k in shared)
    norm_a = math.sqrt(sum(v * v for v in a.values()))
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _load_media_documents(conn: sqlite3.Connection) -> list[dict]:
    media_rows = conn.execute(
        """
        SELECT id, title, original_title, media_type, description, release_date, current_rating
        FROM media
        WHERE hidden = 0 AND trashed_at IS NULL
        """
    ).fetchall()
    if not media_rows:
        return []

    tags_by_media: dict[int, list[str]] = {}
    for r in conn.execute(
        "SELECT mt.media_id, t.name FROM media_tags mt JOIN tags t ON t.id = mt.tag_id"
    ).fetchall():
        tags_by_media.setdefault(r["media_id"], []).append(r["name"])

    genres_by_media: dict[int, list[str]] = {}
    for r in conn.execute(
        "SELECT mg.media_id, g.name FROM media_genres mg JOIN genres g ON g.id = mg.genre_id"
    ).fetchall():
        genres_by_media.setdefault(r["media_id"], []).append(r["name"])

    people_by_media: dict[int, list[str]] = {}
    for r in conn.execute(
        "SELECT mp.media_id, p.name FROM media_people mp JOIN people p ON p.id = mp.person_id"
    ).fetchall():
        people_by_media.setdefault(r["media_id"], []).append(r["name"])

    notes_by_media: dict[int, list[str]] = {}
    for r in conn.execute("SELECT media_id, markdown_content FROM notes").fetchall():
        notes_by_media.setdefault(r["media_id"], []).append(r["markdown_content"])

    quotes_by_media: dict[int, list[str]] = {}
    for r in conn.execute("SELECT media_id, quote_text FROM quotes").fetchall():
        quotes_by_media.setdefault(r["media_id"], []).append(r["quote_text"])

    docs = []
    for row in media_rows:
        mid = row["id"]
        tags = tags_by_media.get(mid, [])
        genres = genres_by_media.get(mid, [])
        people = people_by_media.get(mid, [])
        notes = notes_by_media.get(mid, [])
        quotes = quotes_by_media.get(mid, [])
        combined = " ".join(
            [
                row["title"] or "",
                row["title"] or "",  # double title weight
                row["original_title"] or "",
                row["media_type"] or "",
                row["description"] or "",
                row["release_date"] or "",
                " ".join(tags),
                " ".join(genres),
                " ".join(people),
                " ".join(notes),
                " ".join(quotes),
            ]
        )
        raw_tokens = _tokenize(combined)
        docs.append(
            {
                "id": mid,
                "title": row["title"],
                "media_type": row["media_type"],
                "tags": tags,
                "genres": genres,
                "people": people,
                "combined": combined,
                "tokens": set(raw_tokens),
                "expanded": _expand_tokens(raw_tokens),
                "title_trigrams": _char_trigrams(row["title"] or ""),
                "trigrams": _char_trigrams(
                    f"{row['title'] or ''} {row['description'] or ''} {' '.join(tags)} {' '.join(genres)}"
                ),
            }
        )
    return docs


def semantic_search(
    conn: sqlite3.Connection,
    query: str,
    limit: int = 25,
    offset: int = 0,
) -> list[dict]:
    """Hybrid conceptual + fuzzy search across titles, tags, genres, notes, and quotes."""
    stripped = query.strip()
    if not stripped:
        return []

    docs = _load_media_documents(conn)
    if not docs:
        return []

    q_raw = _tokenize(stripped)
    q_expanded = _expand_tokens(q_raw)
    q_trigrams = _char_trigrams(stripped)
    q_lower = stripped.lower()

    scored: list[dict] = []
    for doc in docs:
        token_sim = _cosine(q_expanded, doc["expanded"])
        title_trigram_sim = _cosine(q_trigrams, doc["title_trigrams"])
        trigram_sim = max(title_trigram_sim * 1.15, _cosine(q_trigrams, doc["trigrams"]))
        title_hit = 0.25 if q_lower in (doc["title"] or "").lower() else 0.0

        exact_hits = [tok for tok in q_raw if tok in doc["tokens"]]
        concept_hits = [
            tok for tok in doc["tokens"] if tok in q_expanded and tok not in exact_hits
        ]

        score = min(1.0, token_sim * 0.62 + trigram_sim * 0.38 + title_hit)
        if score < 0.08 and not exact_hits:
            continue

        matched_facets: list[str] = []
        if exact_hits:
            matched_facets.extend(exact_hits[:3])
        elif concept_hits:
            matched_facets.extend(concept_hits[:3])
        matched_on = (
            f"semantic · {', '.join(matched_facets)}"
            if matched_facets
            else "semantic · fuzzy"
        )

        scored.append(
            {
                "media_id": doc["id"],
                "title": doc["title"],
                "media_type": doc["media_type"],
                "matched_on": matched_on,
                "semantic_score": round(score * 100, 1),
                "rank": -round(score, 6),
            }
        )

    scored.sort(key=lambda item: (-item["semantic_score"], item["title"].lower()))
    return scored[offset : offset + limit]


def find_related_media(
    conn: sqlite3.Connection,
    media_id: int,
    limit: int = 8,
) -> list[dict]:
    """Return top similar media items based on tags, genres, people, and text corpus."""
    docs = _load_media_documents(conn)
    anchor = next((d for d in docs if d["id"] == media_id), None)
    if anchor is None:
        return []

    anchor_tags = set(anchor["tags"])
    anchor_genres = set(anchor["genres"])
    anchor_people = set(anchor["people"])

    results: list[dict] = []
    for doc in docs:
        if doc["id"] == media_id:
            continue
        text_sim = _cosine(anchor["expanded"], doc["expanded"])
        shared_tags = sorted(anchor_tags & set(doc["tags"]))
        shared_genres = sorted(anchor_genres & set(doc["genres"]))
        shared_people = sorted(anchor_people & set(doc["people"]))

        facet_bonus = (
            0.16 * len(shared_tags)
            + 0.14 * len(shared_genres)
            + 0.22 * len(shared_people)
            + (0.05 if doc["media_type"] == anchor["media_type"] else 0.0)
        )
        similarity = min(1.0, text_sim * 0.65 + facet_bonus)
        if similarity < 0.12:
            continue

        reasons = [*(f"#{t}" for t in shared_tags[:2]), *shared_genres[:2], *shared_people[:1]]
        results.append(
            {
                "media_id": doc["id"],
                "title": doc["title"],
                "media_type": doc["media_type"],
                "similarity": round(similarity * 100, 1),
                "reasons": reasons,
            }
        )

    results.sort(key=lambda r: (-r["similarity"], r["title"].lower()))
    return results[:limit]
