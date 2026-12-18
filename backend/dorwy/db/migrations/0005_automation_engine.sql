-- Dorwy — Migration 0005: Automation Engine
-- Implements DORWY Part 9 (Automation Engine, Event System &
-- Productivity Workflows): "Every automation rule follows: Trigger,
-- Conditions, Actions." Both tables here exist to make that literal —
-- a rule is a row, not code, and every time one runs it is written
-- down (Part 9: RULE HISTORY — "Every executed rule creates history.
-- Users should know: which rule executed, when, why, which event
-- triggered it, which actions were performed.").
--
-- What Part 9 explicitly asks for that this migration does NOT model,
-- because they need infrastructure that doesn't exist yet:
--   * a live cron-like scheduler that fires without the app open —
--     that's Part 13 (Job System). `trigger_config_json` +
--     `last_run_at` below hold everything a future scheduler would
--     need to decide what's due; see automation/service.py::due_schedules.
--   * "Apply Workspace" as an action — a `workspaces` table exists as
--     of migration 0012 (Part 10), and `switch_workspace` is a real,
--     callable command, but nothing wires it up as an automation
--     *action type* here (ACTION_TYPES doesn't list it, and dispatch
--     never calls it) — that's still real, unattempted work, just no
--     longer blocked by a missing table.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS automation_rules (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT NOT NULL,
    description         TEXT,
    group_name          TEXT,
    enabled             INTEGER NOT NULL DEFAULT 1,
    priority            TEXT NOT NULL DEFAULT 'normal',  -- low, normal, high, critical
    sort_order          INTEGER NOT NULL DEFAULT 0,       -- Part 9: "Users control execution order"
    trigger             TEXT NOT NULL,
    trigger_config_json TEXT,                              -- schedule triggers only: {"frequency":"weekly","at":"21:00","day_of_week":6}
    conditions_json     TEXT NOT NULL DEFAULT '[]',        -- [{"field":"rating","operator":"at_least","value":9}, ...] — AND'd together
    actions_json        TEXT NOT NULL DEFAULT '[]',        -- [{"type":"add_collection","collection_id":3}, ...] — run in order
    last_run_at         TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (priority IN ('low', 'normal', 'high', 'critical'))
);
CREATE INDEX IF NOT EXISTS idx_automation_rules_trigger ON automation_rules(trigger) WHERE enabled = 1;

-- Execution log (Part 9: RULE HISTORY). Append-only, same as every
-- other history-shaped table in this schema — a rule's log is never
-- silently rewritten, only cleared outright if the user asks
-- (Part 9: LOGGING — "Users may clear logs").
CREATE TABLE IF NOT EXISTS automation_rule_runs (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id                 INTEGER NOT NULL REFERENCES automation_rules(id) ON DELETE CASCADE,
    media_id                INTEGER REFERENCES media(id) ON DELETE CASCADE,
    triggered_by            TEXT NOT NULL,   -- the event name that caused this run
    actions_performed_json  TEXT NOT NULL DEFAULT '[]',
    executed_at             TEXT NOT NULL DEFAULT (datetime('now')),
    error                   TEXT
);
CREATE INDEX IF NOT EXISTS idx_automation_runs_rule ON automation_rule_runs(rule_id, executed_at);
CREATE INDEX IF NOT EXISTS idx_automation_runs_media ON automation_rule_runs(media_id);
