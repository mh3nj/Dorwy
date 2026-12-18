"""SQLite connection management for a single Dorwy library.

Every Dorwy *library* (Part 4/5: MULTIPLE LIBRARIES) is one self-contained
SQLite file. This module knows how to open one safely, with the pragmas
the rest of the codebase assumes are always on, and how to make sure a
brand new library initializes itself on first use (Part 2: "The database
should automatically initialize itself on first launch.").
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from dorwy.db.migrator import apply_pending_migrations


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open a connection to a library database, creating it if needed.

    Always enables foreign keys (SQLite defaults them OFF per-connection)
    and returns rows as ``sqlite3.Row`` so callers can access columns by
    name, which keeps the service layer readable.
    """
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA temp_store = MEMORY")
    conn.execute("PRAGMA cache_size = -16000")
    conn.execute("PRAGMA mmap_size = 268435456")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def ensure_library(db_path: str | Path) -> sqlite3.Connection:
    """Open a library, running any pending migrations first.

    This is the entry point every CLI command should use — it guarantees
    the schema is current before any service function touches the
    connection. Any migrations actually applied are logged (Part 16's
    `logs` table, not `history` — `history.media_id` is scoped to one
    media item, so an app-level event like this has nowhere to hang off
    of there; see `logs/service.py` for the general log this belongs in
    instead). A deliberate, user-facing migration flow with a preview
    and a safety backup first also exists — see
    `migration/service.py::run_migration_with_backup` — for someone who
    wants to see what's about to happen before it happens, rather than
    the silent-on-every-launch behavior here.
    """
    conn = connect(db_path)
    applied = apply_pending_migrations(conn)
    if applied:
        # Deferred import: `logs` has zero dependencies of its own, but
        # importing it at module level here would make `db.connection`
        # (which nearly everything else imports) depend on a sibling
        # package — harmless either way, but the lazy import keeps this
        # module's own dependency footprint exactly what its docstring
        # already claims: "SQLite connection management," nothing more.
        from dorwy.logs.service import log

        versions = ", ".join(f"v{m['version']} ({m['description']})" for m in applied)
        log(conn, "info", "migration", f"Applied {len(applied)} migration(s) on startup: {versions}")
    return conn
