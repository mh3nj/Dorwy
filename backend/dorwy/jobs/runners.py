"""Job execution (Part 13): what actually happens when a Job runs.

Called from `cli.py`'s `run_job` command — the one command that can
take a genuinely long time, since it's where the real work (a library
scan, a backup, a database vacuum...) actually executes, not just gets
queued. Every runner follows the same shape: `start_job` -> do the
work, reporting progress -> `complete_job` or `fail_job`. Exceptions
are caught here rather than left to crash the subprocess, because a
failed job should end up in the `jobs` table as FAILED with a real
message (Part 13: "Failed jobs should display meaningful
information"), not as `cli.py`'s generic `{"ok": false}` envelope.

`library_scan` is the one job type built to be genuinely interruptible
mid-run and resumable across separate calls — see its own docstring
below. Every other job type here completes a single database or
filesystem operation that's already fast enough to run start-to-finish
in one call; they still go through the full Job lifecycle (visible,
logged, appearing in history) even though "pause" isn't meaningful for
a `VACUUM` that finishes in under a second.

`database_restore` is deliberately **not** a job type here — see
`cli.py`'s `_cmd_restore_backup` for why: it has to close the very
connection this module is running on before touching the database
file, which the job lifecycle (which needs that connection to record
completion) can't safely straddle.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from dorwy.artwork import service as artwork_service
from dorwy.jobs import resources as resources_service
from dorwy.jobs import service as jobs_service
from dorwy.library import scanner as library_scanner
from dorwy.metadata import integrity as integrity_service
from dorwy.search import service as search_service

JOB_TYPES = {
    "library_scan",
    "verify_media_files",
    "rebuild_search_index",
    "optimize_database",
    "vacuum_database",
    "integrity_check",
    "database_backup",
    "generate_thumbnails_batch",
    "cache_cleanup",
}


def _run_library_scan(conn: sqlite3.Connection, job: dict, payload: dict) -> dict:
    """Part 13's own first example of "Everything is a Job": "Import
    Library". Runs in batches of 10 files (`scanner.py`'s
    `progress_callback` contract), and after every batch checks
    whether a *different* subprocess has, in the meantime, asked this
    job to pause or cancel — real cooperative interruption between two
    separate processes sharing one SQLite file in WAL mode, not just a
    status label. If paused, calling `run_job` again on the same job
    resumes it: `scan_folder`'s own idempotent skip-already-known-files
    logic means nothing gets re-imported or duplicated either way.
    """
    root_path = payload["root_path"]
    media_type = payload.get("media_type", "movie")

    def on_progress(scanned: int, total: int | None) -> str:
        step = f"Scanned {scanned}" + (f" / {total}" if total else "")
        jobs_service.update_job_progress(conn, job["id"], scanned, total, step=step)
        current_status = jobs_service.get_job(conn, job["id"])["status"]
        return "continue" if current_status == "running" else current_status

    result = library_scanner.scan_folder(conn, root_path, media_type, progress_callback=on_progress)

    if result.interrupted:
        # A concurrent pause_job/cancel_job call already flipped this
        # job's status — nothing left for this call to record.
        return jobs_service.get_job(conn, job["id"])
    return jobs_service.complete_job(conn, job["id"], result=result.as_dict())


def _run_verify_media_files(conn: sqlite3.Connection, job: dict, payload: dict) -> dict:
    jobs_service.update_job_progress(conn, job["id"], 0, None, step="Checking file references")
    report = integrity_service.verify_media_files(conn)
    return jobs_service.complete_job(conn, job["id"], result=report)


def _run_rebuild_search_index(conn: sqlite3.Connection, job: dict, payload: dict) -> dict:
    jobs_service.update_job_progress(conn, job["id"], 0, None, step="Rebuilding search index")
    result = search_service.rebuild_search_index(conn)
    return jobs_service.complete_job(conn, job["id"], result=result)


def _run_optimize_database(conn: sqlite3.Connection, job: dict, payload: dict) -> dict:
    result = resources_service.optimize_database(conn)
    return jobs_service.complete_job(conn, job["id"], result=result)


def _run_vacuum_database(conn: sqlite3.Connection, job: dict, payload: dict) -> dict:
    result = resources_service.vacuum_database(conn)
    return jobs_service.complete_job(conn, job["id"], result=result)


def _run_integrity_check(conn: sqlite3.Connection, job: dict, payload: dict) -> dict:
    result = resources_service.run_integrity_check(conn)
    return jobs_service.complete_job(conn, job["id"], result=result)


def _run_database_backup(conn: sqlite3.Connection, job: dict, payload: dict, db_path: Path, backups_dir: Path) -> dict:
    result = resources_service.create_backup(db_path, backups_dir)
    return jobs_service.complete_job(conn, job["id"], result=result)


def _run_generate_thumbnails_batch(conn: sqlite3.Connection, job: dict, payload: dict, cache_dir: Path) -> dict:
    source_paths = payload["source_paths"]
    jobs_service.update_job_progress(conn, job["id"], 0, len(source_paths), step="Generating thumbnails")
    resolved = artwork_service.generate_thumbnails_batch(cache_dir, source_paths, payload.get("max_size", 320))
    jobs_service.update_job_progress(conn, job["id"], len(source_paths), len(source_paths))
    return jobs_service.complete_job(conn, job["id"], result={"resolved_count": len(resolved)})


def _run_cache_cleanup(conn: sqlite3.Connection, job: dict, payload: dict, cache_dir: Path) -> dict:
    result = resources_service.clear_cache(cache_dir, subfolder=payload.get("subfolder"))
    return jobs_service.complete_job(conn, job["id"], result=result)


def run_job(
    conn: sqlite3.Connection,
    job_id: int,
    db_path: str | Path,
    cache_dir: str | Path,
    backups_dir: str | Path,
) -> dict:
    job = jobs_service.get_job(conn, job_id)
    if job["job_type"] not in JOB_TYPES:
        return jobs_service.fail_job(conn, job_id, f"Unknown or unsupported job type: {job['job_type']!r}")

    job = jobs_service.start_job(conn, job_id)
    payload = job["payload"] or {}
    db_path, cache_dir, backups_dir = Path(db_path), Path(cache_dir), Path(backups_dir)

    try:
        if job["job_type"] == "library_scan":
            return _run_library_scan(conn, job, payload)
        if job["job_type"] == "verify_media_files":
            return _run_verify_media_files(conn, job, payload)
        if job["job_type"] == "rebuild_search_index":
            return _run_rebuild_search_index(conn, job, payload)
        if job["job_type"] == "optimize_database":
            return _run_optimize_database(conn, job, payload)
        if job["job_type"] == "vacuum_database":
            return _run_vacuum_database(conn, job, payload)
        if job["job_type"] == "integrity_check":
            return _run_integrity_check(conn, job, payload)
        if job["job_type"] == "database_backup":
            return _run_database_backup(conn, job, payload, db_path, backups_dir)
        if job["job_type"] == "generate_thumbnails_batch":
            return _run_generate_thumbnails_batch(conn, job, payload, cache_dir)
        if job["job_type"] == "cache_cleanup":
            return _run_cache_cleanup(conn, job, payload, cache_dir)
        return jobs_service.fail_job(conn, job_id, f"No runner implemented for job type: {job['job_type']!r}")
    except Exception as exc:  # noqa: BLE001 - a job must end up FAILED here, never crash the subprocess
        return jobs_service.fail_job(conn, job_id, str(exc))
