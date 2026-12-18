"""Versioned, repeatable database migrations.

Part 3 (MIGRATIONS) and Part 17 (COMPATIBILITY, MIGRATION & LONG-TERM
SUSTAINABILITY) both require that schema changes are versioned, tracked,
and safe to re-run. This module is intentionally small: migrations are
plain ``.sql`` files named ``NNNN_description.sql`` in
``dorwy/db/migrations/``, applied in order inside a single transaction
each, with the applied version recorded in ``schema_migrations``.

Nothing here talks about *what* the schema looks like — that lives in
the migration files themselves, starting with ``0001_initial.sql``.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

_FILENAME_RE = re.compile(r"^(?P<version>\d{4})_(?P<description>.+)\.sql$")


def _ensure_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version     INTEGER PRIMARY KEY,
            description TEXT NOT NULL,
            applied_at  TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.commit()


def get_applied_versions(conn: sqlite3.Connection) -> set[int]:
    _ensure_migrations_table(conn)
    rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    return {row["version"] for row in rows}


def discover_migrations(migrations_dir: Path = MIGRATIONS_DIR) -> list[tuple[int, str, Path]]:
    """Return (version, description, path) tuples sorted by version."""
    migrations: list[tuple[int, str, Path]] = []
    for path in migrations_dir.glob("*.sql"):
        match = _FILENAME_RE.match(path.name)
        if not match:
            continue
        migrations.append((int(match.group("version")), match.group("description"), path))
    return sorted(migrations, key=lambda item: item[0])


def apply_pending_migrations(
    conn: sqlite3.Connection, migrations_dir: Path = MIGRATIONS_DIR
) -> list[dict]:
    """Apply every migration newer than the database's current version.

    Returns ``{"version": int, "description": str}`` for each migration
    that was newly applied, oldest first (empty if the database was
    already current). Each migration runs inside its own transaction —
    if one fails, earlier ones stay applied and the error surfaces to
    the caller rather than being swallowed, per Part 2: "The
    application should fail gracefully" but never silently.

    The richer return shape (not just version numbers) exists for Part
    17's own "After every migration, generate a report" requirement —
    see `migration/service.py::run_migration_with_backup` for the full
    report (version-from/to, warnings, a safety backup) and
    `db/connection.py::ensure_library`, which logs this same list to
    the `logs` table (Part 16) whenever it's non-empty. Not `history` —
    that table is scoped to one `media_id` per row, which an app-level
    event like "a migration ran" has no natural value for.
    """
    _ensure_migrations_table(conn)
    applied = get_applied_versions(conn)
    newly_applied: list[dict] = []

    for version, description, path in discover_migrations(migrations_dir):
        if version in applied:
            continue
        sql = path.read_text(encoding="utf-8")
        with conn:
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations (version, description) VALUES (?, ?)",
                (version, description),
            )
        newly_applied.append({"version": version, "description": description})

    return newly_applied
