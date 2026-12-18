-- Dorwy — Migration 0011: Testing, Diagnostics, Safe Mode & Recovery
-- Implements the persisted half of DORWY Part 16.
--
-- Safe Mode itself needs no new table — it's one flag in the existing
-- `settings` table (see `settings/service.py::is_safe_mode_active`),
-- consistent with Part 3's own "SETTINGS: a plain key/value table is
-- enough" reasoning. What genuinely needs new, durable storage is the
-- two things Part 16 asks Dorwy to actually *remember*: a real
-- application log (the Log Viewer needs something to view — the
-- existing `history` table is a user-facing audit trail of actions
-- *taken*, not a severity-leveled record of what went wrong under the
-- hood), and a history of recovery/diagnostic actions so "Users should
-- always know what actions were performed" is answerable after the
-- fact, not just in the moment.

PRAGMA foreign_keys = ON;

-- LOGS: a general, severity-leveled application log — distinct from
-- `history` (user actions), `plugin_errors` (Part 15, one plugin's own
-- failures), and `automation_rule_runs.error` (Part 9, one rule's own
-- failures). Those three keep logging to their own tables — this one
-- is where genuinely cross-cutting events land: an uncaught exception
-- at the `cli.py` boundary, a failed job, a plugin auto-disabling
-- itself. See `logs/service.py` for the real write call sites.
CREATE TABLE IF NOT EXISTS logs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    level        TEXT NOT NULL,   -- debug, info, warning, error
    component    TEXT NOT NULL,   -- e.g. "cli:enable_plugin", "job:library_scan", "plugin:com.example.x"
    message      TEXT NOT NULL,
    context_json TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_logs_level_created ON logs(level, created_at);
CREATE INDEX IF NOT EXISTS idx_logs_component ON logs(component);

-- RECOVERY HISTORY: "Maintain history of: Repairs, Recoveries,
-- Restores, Diagnostics, Benchmark Runs." One row per invocation of
-- anything in the Recovery Center or Diagnostics Center —
-- `result_json` holds whatever that specific tool returned, so this
-- table stays generic rather than growing a column per tool.
CREATE TABLE IF NOT EXISTS recovery_history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    action_type  TEXT NOT NULL,   -- e.g. "repair", "diagnostic", "benchmark", "reset"
    action_name  TEXT NOT NULL,   -- e.g. "repair_broken_references", "run_diagnostics"
    outcome      TEXT NOT NULL,   -- "success" or "failure"
    result_json  TEXT NOT NULL DEFAULT '{}',
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_recovery_history_created ON recovery_history(created_at);
