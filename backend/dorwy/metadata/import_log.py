"""Reads import run reports (Part 6: IMPORT LOG).

Writing a row happens inside `library.scanner.scan_folder` itself,
since that's the one place that already has every number this report
needs. This module only reads them back.
"""

from __future__ import annotations

import sqlite3


def list_import_runs(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM import_runs ORDER BY started_at DESC, id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]
