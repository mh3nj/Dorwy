"""Resource Manager (Part 13: RESOURCE MANAGER, RESOURCE LIMITS, CACHE
MANAGEMENT, DATABASE MAINTENANCE).

Every number here is read live off disk or the database at call
time — the same "never store what you can recompute" principle from
Part 12 applies just as much to resource stats as it does to insights.

**CPU and memory usage are the one honest gap.** This process is a
fresh `python3 -m dorwy.cli` subprocess per command (see `cli.py`'s
module docstring) — by the time any number this function returned
reached the frontend, the process that measured it would already be
gone. "The app's" live CPU/memory usage doesn't have a meaningful home
here; it belongs on the Rust side, which actually persists for the
app's lifetime and has real OS process APIs available. This returns
`None` for both rather than a number that would just describe one
short-lived subprocess measuring itself — see docs/ARCHITECTURE.md.
"""

from __future__ import annotations

import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from dorwy.settings.service import get_setting, set_setting

RESOURCE_LIMIT_DEFAULTS = {
    "max_concurrent_jobs": "2",
    "max_cache_size_mb": "2048",
    "max_thumbnail_cache_mb": "512",
    "max_search_index_cache_mb": "256",
    "pause_heavy_jobs_on_battery": "false",
    "reduce_cpu_on_battery": "false",
    "delay_indexing_while_media_playing": "true",
}


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


# ---------------------------------------------------------------------
# Resource usage (Part 13: RESOURCE MANAGER)
# ---------------------------------------------------------------------

def get_resource_usage(
    conn: sqlite3.Connection, db_path: str | Path, cache_dir: str | Path, assets_dir: str | Path
) -> dict:
    from dorwy.jobs.service import list_jobs

    db_path, cache_dir, assets_dir = Path(db_path), Path(cache_dir), Path(assets_dir)
    active_jobs = list_jobs(conn, status="running", limit=1000)
    search_index_entries = conn.execute("SELECT COUNT(*) AS n FROM search_index").fetchone()["n"]

    return {
        "database_size_bytes": db_path.stat().st_size if db_path.exists() else 0,
        "cache_size_bytes": _dir_size_bytes(cache_dir),
        "thumbnail_cache_bytes": _dir_size_bytes(cache_dir / "thumbnails"),
        "artwork_size_bytes": _dir_size_bytes(assets_dir),
        "search_index_entries": search_index_entries,
        "active_jobs": len(active_jobs),
        # This process only ever opens one library's database at a time
        # (see cli.py) — "open libraries" from any single command's
        # vantage point is always exactly this one.
        "open_libraries": 1,
        "cpu_percent": None,
        "memory_bytes": None,
    }


# ---------------------------------------------------------------------
# Resource limits (Part 13: RESOURCE LIMITS, POWER AWARENESS)
# ---------------------------------------------------------------------

def get_resource_limits(conn: sqlite3.Connection) -> dict:
    return {key: get_setting(conn, key, default) for key, default in RESOURCE_LIMIT_DEFAULTS.items()}


def set_resource_limit(conn: sqlite3.Connection, key: str, value: str) -> dict:
    if key not in RESOURCE_LIMIT_DEFAULTS:
        raise ValueError(f"Unknown resource limit: {key!r}. Expected one of {sorted(RESOURCE_LIMIT_DEFAULTS)}")
    set_setting(conn, key, value)
    return get_resource_limits(conn)


# ---------------------------------------------------------------------
# Cache management (Part 13: CACHE MANAGEMENT)
# ---------------------------------------------------------------------

def get_cache_breakdown(cache_dir: str | Path) -> dict:
    cache_dir = Path(cache_dir)
    if not cache_dir.exists():
        return {"total_bytes": 0, "by_subfolder": {}}

    by_subfolder: dict[str, int] = {}
    total = 0
    for child in sorted(cache_dir.iterdir()):
        if child.is_dir():
            size = _dir_size_bytes(child)
            by_subfolder[child.name] = size
            total += size
    loose = sum(f.stat().st_size for f in cache_dir.glob("*") if f.is_file())
    if loose:
        by_subfolder["(other)"] = loose
        total += loose
    return {"total_bytes": total, "by_subfolder": by_subfolder}


def clear_cache(cache_dir: str | Path, subfolder: str | None = None) -> dict:
    """Clear all cache, or just one subfolder (Part 13: "Selective
    Cleanup"). Never touches anything outside `cache_dir` — artwork
    lives in `assets_dir`, a completely separate tree, which is how
    "Deleting cache must never delete user data" stays true by
    construction rather than by convention. Safe to run any time: the
    thumbnail cache regenerates on demand (see `artwork/service.py`).
    """
    cache_dir = Path(cache_dir)
    target = cache_dir / subfolder if subfolder else cache_dir
    if not target.exists():
        return {"cleared": False, "bytes_freed": 0}

    freed = _dir_size_bytes(target)
    if subfolder:
        shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)
    else:
        for child in cache_dir.iterdir():
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    return {"cleared": True, "bytes_freed": freed}


# ---------------------------------------------------------------------
# Database maintenance (Part 13: DATABASE MAINTENANCE)
# ---------------------------------------------------------------------

def run_integrity_check(conn: sqlite3.Connection) -> dict:
    messages = [row[0] for row in conn.execute("PRAGMA integrity_check").fetchall()]
    return {"ok": messages == ["ok"], "messages": messages}


def optimize_database(conn: sqlite3.Connection) -> dict:
    conn.execute("PRAGMA optimize")
    conn.commit()
    return {"optimized": True}


def vacuum_database(conn: sqlite3.Connection) -> dict:
    conn.execute("VACUUM")
    return {"vacuumed": True}


def create_backup(db_path: str | Path, backups_dir: str | Path) -> dict:
    """"Always create backups before risky operations" (Part 13).

    Uses SQLite's own backup API (`sqlite3.Connection.backup`) rather
    than a plain file copy — the database runs in WAL mode (see
    `db/connection.py`), where recently committed data can live in a
    separate `-wal` file that a raw `shutil.copy2` of just the main
    `.db` file would silently miss. The backup API reads the live,
    fully-consistent database (WAL contents included) and writes one
    complete, self-contained file — the same approach every serious
    SQLite backup tool uses.
    """
    db_path, backups_dir = Path(db_path), Path(backups_dir)
    backups_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_path = backups_dir / f"{db_path.stem}_{timestamp}.db"

    source = sqlite3.connect(str(db_path))
    try:
        target = sqlite3.connect(str(backup_path))
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()

    return {"backup_path": str(backup_path), "size_bytes": backup_path.stat().st_size}


def list_backups(backups_dir: str | Path) -> list[dict]:
    backups_dir = Path(backups_dir)
    if not backups_dir.exists():
        return []
    entries = [
        {
            "path": str(path),
            "name": path.name,
            "size_bytes": path.stat().st_size,
            "created_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat(),
        }
        for path in backups_dir.glob("*.db")
    ]
    return sorted(entries, key=lambda entry: entry["created_at"], reverse=True)


def restore_backup(backup_path: str | Path, db_path: str | Path) -> dict:
    """Restores by copying a backup over the live database file.

    Deliberately takes no `conn` — the caller (`cli.py`'s
    `_cmd_restore_backup`) must close its connection to `db_path`
    *before* calling this, since overwriting a database file out from
    under an open connection is exactly the kind of corruption Part 2's
    "never risk user data" promise rules out. This function only knows
    paths, which keeps that safety requirement visible at the call
    site instead of hidden inside here.

    Also removes any leftover `-wal`/`-shm` sidecar files next to
    `db_path`: a backup produced by `create_backup` is a complete,
    self-contained file with nothing pending in a WAL, but a *stale*
    `-wal` file left over from `db_path`'s previous life would make
    SQLite try to replay old, no-longer-relevant changes on top of the
    freshly restored file the next time something opens it.
    """
    backup_path, db_path = Path(backup_path), Path(db_path)
    if not backup_path.exists():
        raise FileNotFoundError(f"No such backup: {backup_path}")

    shutil.copy2(backup_path, db_path)
    for suffix in ("-wal", "-shm"):
        stale = db_path.with_name(db_path.name + suffix)
        if stale.exists():
            stale.unlink()

    return {"restored_from": str(backup_path), "restored_to": str(db_path)}
