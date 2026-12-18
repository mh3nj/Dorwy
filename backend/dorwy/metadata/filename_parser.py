"""Offline filename parsing for the importer's first-pass guesses.

Every result here is a *guess* — Part 6: "Guessed: Estimated using
filename parsing. Needs review." Nothing here ever claims certainty;
the scanner records these through `metadata.service.set_field_guess`
so they carry confidence='guessed' and can always be overridden or
locked by the user.

Deliberately narrow in scope: this does not attempt to clean up a
display title (`library.scanner.clean_title_from_filename` already
owns that, and is covered by its own tests) — it only pulls the two
signals that are both reliable *and* purely offline: a plausible
release year, and a season/episode marker.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_YEAR_RE = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")
_EPISODE_RE = re.compile(r"[Ss](\d{1,2})[Ee](\d{1,3})")


@dataclass
class FilenameGuess:
    year: int | None = None
    season: int | None = None
    episode: int | None = None
    is_episode: bool = False


def parse_filename(filename: str) -> FilenameGuess:
    """Extract a best-effort year and season/episode marker, nothing more."""
    stem = Path(filename).stem

    episode_match = _EPISODE_RE.search(stem)
    season = int(episode_match.group(1)) if episode_match else None
    episode = int(episode_match.group(2)) if episode_match else None

    year_match = _YEAR_RE.search(stem)
    year = int(year_match.group(1)) if year_match else None

    return FilenameGuess(
        year=year,
        season=season,
        episode=episode,
        is_episode=episode_match is not None,
    )
