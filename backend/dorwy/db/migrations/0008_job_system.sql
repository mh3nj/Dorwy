-- Dorwy — Migration 0008: Job System
-- Implements the persisted half of DORWY Part 13 (Job System,
-- Background Tasks, Resource Management & Performance).
--
-- Architectural note (see docs/ARCHITECTURE.md for the full version):
-- the Python backend runs as a subprocess per Tauri command, not a
-- persistent daemon — there is no process sitting in the background
-- between calls for a job to run "in." That means a job's state
-- machine (PENDING/RUNNING/PAUSED/...) has to be honest about what it
-- actually models: for most job types, one subprocess call walks a
-- job all the way from RUNNING to COMPLETED/FAILED in one shot, fully
-- tracked and logged, but not literally interruptible mid-call. The
-- one job type built to be genuinely chunked and resumable across
-- multiple calls — matching Part 13's own first example, "Import
-- Library" — is `library_scan`; see `jobs/runners.py`.
--
-- RESOURCE LIMITS and POWER AWARENESS (Part 13) are configuration —
-- they reuse the existing `settings` key/value table (see
-- `jobs/resources.py`) rather than getting dedicated columns here.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS jobs (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    job_type           TEXT NOT NULL,   -- library_scan, generate_thumbnails, verify_media_files,
                                          -- database_backup, database_restore, database_optimize,
                                          -- database_integrity_check, rebuild_search_index,
                                          -- cache_cleanup, export_data
    category           TEXT NOT NULL,   -- import, maintenance, export, cache
    status             TEXT NOT NULL DEFAULT 'pending',
    priority           TEXT NOT NULL DEFAULT 'normal',
    progress_current   INTEGER NOT NULL DEFAULT 0,
    progress_total     INTEGER,
    current_step       TEXT,
    payload_json       TEXT,             -- original parameters — what retry/duplicate re-run with
    checkpoint_json     TEXT,             -- resume state for chunked job types
    result_json        TEXT,
    error_message      TEXT,
    depends_on_job_id  INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    created_at         TEXT NOT NULL DEFAULT (datetime('now')),
    started_at         TEXT,
    finished_at        TEXT,
    CHECK (status IN ('pending', 'running', 'paused', 'completed', 'cancelled', 'failed', 'waiting', 'retrying')),
    CHECK (priority IN ('low', 'normal', 'high', 'critical'))
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_type ON jobs(job_type);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at);

CREATE TABLE IF NOT EXISTS job_logs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id     INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    level      TEXT NOT NULL DEFAULT 'info',
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (level IN ('info', 'warning', 'error'))
);
CREATE INDEX IF NOT EXISTS idx_job_logs_job ON job_logs(job_id);
