"""The Job Queue (Part 13): every long-running operation becomes a
tracked, visible, controllable Job.

**Architectural honesty first**, because it shapes everything below:
the Python backend is a subprocess invoked fresh per Tauri command —
see `cli.py`'s module docstring. There is no persistent process for a
job to keep running in between calls. So "PAUSE" and "CANCEL" here
don't interrupt a call that's already in progress (nothing can, from
outside that same call) — they set a signal this job's *next* call
checks before doing more work. For job types that complete in a single
call, that signal is simply never consulted, and pause/cancel just
means "don't call this again" from the caller's side, with the job
correctly parked in that state either way. `jobs/runners.py` is where
this actually gets exercised: `library_scan` is written to check the
signal between batches, so pause/resume/cancel are genuinely
meaningful for it, not just state-machine theater.
"""

from __future__ import annotations

import json
import sqlite3

from dorwy.logs import service as logs_service
from dorwy.settings.service import is_safe_mode_active

STATUSES = {"pending", "running", "paused", "completed", "cancelled", "failed", "waiting", "retrying"}
PRIORITIES = {"low", "normal", "high", "critical"}


def _row_to_dict(row: sqlite3.Row) -> dict:
    data = dict(row)
    for key in ("payload_json", "checkpoint_json", "result_json"):
        if data.get(key):
            data[key.removesuffix("_json")] = json.loads(data[key])
        else:
            data[key.removesuffix("_json")] = None
        del data[key]
    return data


def create_job(
    conn: sqlite3.Connection,
    job_type: str,
    category: str,
    payload: dict | None = None,
    priority: str = "normal",
    depends_on_job_id: int | None = None,
) -> dict:
    if priority not in PRIORITIES:
        raise ValueError(f"Unknown priority: {priority!r}. Expected one of {sorted(PRIORITIES)}")
    # Part 16: SAFE MODE — "Disable: Background Jobs." Refuses new work
    # outright rather than silently queuing it for later — Recovery
    # Center tools never go through this function in the first place
    # (they call `resources.py`/`search.py` directly), which is exactly
    # what keeps them working while this refuses everything else; see
    # `settings.is_safe_mode_active`'s own docstring for the full
    # picture.
    if is_safe_mode_active(conn):
        raise ValueError("Background jobs are disabled while Safe Mode is active.")

    # DEPENDENCIES: "The queue should understand dependencies." A job
    # whose dependency hasn't finished yet starts life waiting, not
    # pending, so the Job Manager can show *why* it isn't running yet.
    status = "pending"
    if depends_on_job_id is not None:
        dependency = conn.execute("SELECT status FROM jobs WHERE id = ?", (depends_on_job_id,)).fetchone()
        if dependency is None:
            raise ValueError(f"No such job to depend on: {depends_on_job_id}")
        if dependency["status"] != "completed":
            status = "waiting"

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO jobs (job_type, category, status, priority, payload_json, depends_on_job_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (job_type, category, status, priority, json.dumps(payload) if payload is not None else None, depends_on_job_id),
        )
    return get_job(conn, cursor.lastrowid)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict:
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise ValueError(f"No such job: {job_id}")
    return _row_to_dict(row)


def list_jobs(
    conn: sqlite3.Connection, status: str | None = None, category: str | None = None, limit: int = 50
) -> list[dict]:
    clauses, params = [], []
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if category is not None:
        clauses.append("category = ?")
        params.append(category)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)

    rows = conn.execute(
        f"""
        SELECT * FROM jobs {where}
        ORDER BY
            CASE priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END,
            created_at DESC
        LIMIT ?
        """,
        params,
    ).fetchall()
    return [_row_to_dict(row) for row in rows]


def _release_waiting_dependents(conn: sqlite3.Connection, completed_job_id: int) -> None:
    conn.execute(
        "UPDATE jobs SET status = 'pending' WHERE depends_on_job_id = ? AND status = 'waiting'",
        (completed_job_id,),
    )


def start_job(conn: sqlite3.Connection, job_id: int) -> dict:
    job = get_job(conn, job_id)
    if job["status"] == "waiting":
        raise ValueError("This job is waiting on a dependency that hasn't completed yet")
    if job["status"] not in {"pending", "paused", "retrying"}:
        raise ValueError(f"Cannot start a job in status {job['status']!r}")
    with conn:
        conn.execute(
            "UPDATE jobs SET status = 'running', started_at = COALESCE(started_at, datetime('now')) WHERE id = ?",
            (job_id,),
        )
    log_job_message(conn, job_id, "Job started")
    return get_job(conn, job_id)


def update_job_progress(
    conn: sqlite3.Connection, job_id: int, current: int, total: int | None = None, step: str | None = None
) -> dict:
    with conn:
        if total is not None:
            conn.execute(
                "UPDATE jobs SET progress_current = ?, progress_total = ?, current_step = COALESCE(?, current_step) WHERE id = ?",
                (current, total, step, job_id),
            )
        else:
            conn.execute(
                "UPDATE jobs SET progress_current = ?, current_step = COALESCE(?, current_step) WHERE id = ?",
                (current, step, job_id),
            )
    return get_job(conn, job_id)


def set_job_checkpoint(conn: sqlite3.Connection, job_id: int, checkpoint: dict) -> None:
    with conn:
        conn.execute("UPDATE jobs SET checkpoint_json = ? WHERE id = ?", (json.dumps(checkpoint), job_id))


def complete_job(conn: sqlite3.Connection, job_id: int, result: dict | None = None) -> dict:
    with conn:
        conn.execute(
            """
            UPDATE jobs SET status = 'completed', finished_at = datetime('now'), result_json = ?,
                            progress_current = COALESCE(progress_total, progress_current)
            WHERE id = ?
            """,
            (json.dumps(result) if result is not None else None, job_id),
        )
        _release_waiting_dependents(conn, job_id)
    log_job_message(conn, job_id, "Job completed")
    return get_job(conn, job_id)


def fail_job(conn: sqlite3.Connection, job_id: int, error_message: str) -> dict:
    job_type = conn.execute("SELECT job_type FROM jobs WHERE id = ?", (job_id,)).fetchone()
    with conn:
        conn.execute(
            "UPDATE jobs SET status = 'failed', finished_at = datetime('now'), error_message = ? WHERE id = ?",
            (error_message, job_id),
        )
    log_job_message(conn, job_id, error_message, level="error")
    # Part 16: LOG VIEWER — a failed job is exactly the kind of
    # cross-cutting event the general application log exists for,
    # alongside this job's own `job_logs` entry above (which
    # `log_job_message` just wrote) — one is this job's own detail
    # view, the other is "what's gone wrong across the whole app,
    # regardless of which job it was."
    logs_service.log(
        conn, "error", f"job:{job_type['job_type'] if job_type else 'unknown'}", error_message,
        context={"job_id": job_id},
    )
    return get_job(conn, job_id)


def pause_job(conn: sqlite3.Connection, job_id: int) -> dict:
    job = get_job(conn, job_id)
    if job["status"] not in {"running", "pending"}:
        raise ValueError(f"Cannot pause a job in status {job['status']!r}")
    with conn:
        conn.execute("UPDATE jobs SET status = 'paused' WHERE id = ?", (job_id,))
    log_job_message(conn, job_id, "Job paused")
    return get_job(conn, job_id)


def resume_job(conn: sqlite3.Connection, job_id: int) -> dict:
    job = get_job(conn, job_id)
    if job["status"] != "paused":
        raise ValueError(f"Cannot resume a job in status {job['status']!r}")
    with conn:
        conn.execute("UPDATE jobs SET status = 'pending' WHERE id = ?", (job_id,))
    log_job_message(conn, job_id, "Job resumed")
    return get_job(conn, job_id)


def cancel_job(conn: sqlite3.Connection, job_id: int) -> dict:
    job = get_job(conn, job_id)
    if job["status"] in {"completed", "cancelled", "failed"}:
        raise ValueError(f"Cannot cancel a job that is already {job['status']}")
    with conn:
        conn.execute("UPDATE jobs SET status = 'cancelled', finished_at = datetime('now') WHERE id = ?", (job_id,))
    log_job_message(conn, job_id, "Job cancelled")
    return get_job(conn, job_id)


def retry_job(conn: sqlite3.Connection, job_id: int) -> dict:
    job = get_job(conn, job_id)
    if job["status"] != "failed":
        raise ValueError(f"Cannot retry a job in status {job['status']!r}")
    with conn:
        conn.execute(
            """
            UPDATE jobs SET status = 'retrying', error_message = NULL, progress_current = 0,
                            checkpoint_json = NULL, started_at = NULL, finished_at = NULL
            WHERE id = ?
            """,
            (job_id,),
        )
    log_job_message(conn, job_id, "Job queued for retry")
    return get_job(conn, job_id)


def duplicate_job(conn: sqlite3.Connection, job_id: int) -> dict:
    job = get_job(conn, job_id)
    return create_job(conn, job["job_type"], job["category"], payload=job["payload"], priority=job["priority"])


def set_job_priority(conn: sqlite3.Connection, job_id: int, priority: str) -> dict:
    if priority not in PRIORITIES:
        raise ValueError(f"Unknown priority: {priority!r}. Expected one of {sorted(PRIORITIES)}")
    with conn:
        conn.execute("UPDATE jobs SET priority = ? WHERE id = ?", (priority, job_id))
    return get_job(conn, job_id)


def delete_job(conn: sqlite3.Connection, job_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))


def clear_finished_jobs(conn: sqlite3.Connection) -> int:
    """Clears completed/cancelled jobs from the list (not failed ones —
    those stay until the user has actually seen and dismissed them)."""
    with conn:
        cursor = conn.execute("DELETE FROM jobs WHERE status IN ('completed', 'cancelled')")
    return cursor.rowcount


# ---------------------------------------------------------------------
# Job logs (Part 13: JOB LOGS)
# ---------------------------------------------------------------------

def log_job_message(conn: sqlite3.Connection, job_id: int, message: str, level: str = "info") -> None:
    with conn:
        conn.execute(
            "INSERT INTO job_logs (job_id, level, message) VALUES (?, ?, ?)", (job_id, level, message)
        )


def list_job_logs(conn: sqlite3.Connection, job_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM job_logs WHERE job_id = ? ORDER BY created_at ASC", (job_id,)
    ).fetchall()
    return [dict(row) for row in rows]


def export_job_log(conn: sqlite3.Connection, job_id: int) -> str:
    job = get_job(conn, job_id)
    lines = [f"Job #{job_id}: {job['job_type']} ({job['status']})", ""]
    for entry in list_job_logs(conn, job_id):
        lines.append(f"[{entry['created_at']}] {entry['level'].upper()}: {entry['message']}")
    return "\n".join(lines) + "\n"


def delete_job_log(conn: sqlite3.Connection, job_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM job_logs WHERE job_id = ?", (job_id,))
