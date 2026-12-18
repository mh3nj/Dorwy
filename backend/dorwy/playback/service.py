"""Playback hand-off — "play this file in whatever the OS opens it with".

Dorwy deliberately has no player of its own (Part 2: "Playback stays
with whatever player you already use"). This module is the thin bridge
that makes that literal: it hands a media item's file to the operating
system's shell, so the file opens in exactly the app the user has
already associated with that file type — PotPlayer, KMPlayer, mpv,
VLC, MusicBee, whatever. Dorwy neither knows nor cares which one it
is; each user gets their own default.

The actual open is a one-line delegation per platform (os.startfile /
`open` / `xdg-open`), so there is nothing here to misconfigure and no
player preference to manage inside Dorwy.
"""

from __future__ import annotations

import os
import platform
import sqlite3
import subprocess  # noqa: S404  (only ever spawns the OS's own shell-open helper)
from pathlib import Path


def get_media_files(conn: sqlite3.Connection, media_id: int) -> list[dict]:
    """Every file registered for one media item, primary first.

    The scanner (library/scanner.py) inserts rows in scan order, which
    means the item's principal file is normally row 1; stable ordering
    keeps "open in default app" deterministic about which file it
    means when a media item has several.
    """
    rows = conn.execute(
        """
        SELECT id, media_id, absolute_path, relative_path, file_size,
               last_modified, missing_since, created_at
        FROM media_files
        WHERE media_id = ?
        ORDER BY id
        """,
        (media_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _record_history(conn: sqlite3.Connection, media_id: int, action: str) -> None:
    conn.execute(
        "INSERT INTO history (media_id, action) VALUES (?, ?)",
        (media_id, action),
    )


def open_file_in_default_app(conn: sqlite3.Connection, media_id: int, file_id: int | None = None) -> dict:
    """Open one of a media item's files with the OS default association.

    `file_id` picks a specific row when an item has several files;
    omitted, it means the first one. Raises ValueError (never a silent
    no-op) when the item has no file or the file is no longer on disk,
    so the UI can show a real message instead of appearing to have
    started playback.
    """
    files = get_media_files(conn, media_id)
    if not files:
        raise ValueError(
            f"Media item {media_id} has no file registered — it was probably imported "
            "without a scan folder, or its file rows were removed."
        )

    if file_id is not None:
        chosen = next((f for f in files if f["id"] == file_id), None)
        if chosen is None:
            raise ValueError(f"Media item {media_id} has no file with id {file_id}.")
    else:
        chosen = files[0]

    path = Path(chosen["absolute_path"])
    if not path.exists():
        raise ValueError(
            f"File not found on disk: {path} — run Health → Verify media files to refresh the library."
        )

    system = platform.system()
    if system == "Windows":
        # os.startfile asks the Windows shell to open the path exactly as
        # a double-click in Explorer would — the user's own file-type
        # association decides the app.
        os.startfile(str(path))  # noqa: S606  (shell hand-off, no command line involved)
    elif system == "Darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])

    with conn:
        _record_history(conn, media_id, "opened_in_default_app")

    return {
        "media_id": media_id,
        "file_id": chosen["id"],
        "opened_path": str(path),
        "exists": True,
    }
