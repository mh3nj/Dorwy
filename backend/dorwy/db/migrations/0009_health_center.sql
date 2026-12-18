-- Dorwy — Migration 0009: Health Center
-- Implements the persisted half of DORWY Part 14 (Health Center,
-- Self-Healing, Maintenance & Data Integrity).
--
-- Almost every individual health check reads primary data that
-- already exists — this migration adds exactly one table. Repairs
-- taken from the Health Center are logged through the existing
-- `history` table (action = 'health_repair') rather than a second
-- log table, the same way Part 13's jobs reused `settings` for
-- resource limits instead of inventing parallel storage.

PRAGMA foreign_keys = ON;

-- HEALTH HISTORY: "Maintain a history of: Health Checks, Repairs,
-- Optimizations, Warnings, Resolved Issues." One row per completed
-- health check run, with the full report preserved as JSON so a past
-- run can always be inspected in full, not just its headline score.
CREATE TABLE IF NOT EXISTS health_check_runs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    score_label    TEXT NOT NULL,   -- excellent, good, needs_attention, warning, critical
    score_value    INTEGER NOT NULL,
    issue_count    INTEGER NOT NULL,
    critical_count INTEGER NOT NULL,
    warning_count  INTEGER NOT NULL,
    report_json    TEXT NOT NULL,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_health_check_runs_created ON health_check_runs(created_at);
