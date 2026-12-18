"""Shared helpers for the backend test suite."""

from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

from dorwy.db.connection import ensure_library
from dorwy.logs.service import clear_logs


def temp_library() -> tuple[sqlite3.Connection, Path, tempfile.TemporaryDirectory]:
    """Create a freshly-migrated library database in a temp directory.

    Every brand new database has every migration pending, so
    `ensure_library` (correctly — see Part 17) logs one "migration
    applied" entry the instant it's created. Cleared here so tests
    against `logs/service.py` get the empty-log starting point they
    actually want to test from, without special-casing that one entry
    in every test that happens to touch logging.
    """
    tmp_dir = tempfile.TemporaryDirectory()
    db_path = Path(tmp_dir.name) / "library.db"
    conn = ensure_library(db_path)
    clear_logs(conn)
    return conn, db_path, tmp_dir


def insert_media(conn: sqlite3.Connection, title: str = "Test Movie", media_type: str = "movie") -> int:
    cursor = conn.execute(
        "INSERT INTO media (media_type, title, sort_title) VALUES (?, ?, ?)",
        (media_type, title, title.lower()),
    )
    conn.commit()
    return cursor.lastrowid
