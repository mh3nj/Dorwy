-- Dorwy — Migration 0013: Plugin Runtime (entry_point)
--
-- Fills the gap migration 0010's own comment named explicitly: "no
-- sandboxed runtime to safely execute third-party code in... not
-- attempted this pass." One is added alongside this migration
-- (`plugins/runtime.py` — read its module docstring for the full
-- security model). This migration is the one schema change that
-- runtime needs: a place to record which file, inside a plugin's own
-- folder, is actually invoked.
--
-- `entry_point` is nullable and optional by design, not an oversight —
-- a plugin that only registers declarative capabilities (a theme, a
-- health check that's really just config) never needed code to run in
-- the first place, and migration 0010's "plugins are data, not code"
-- model is still exactly correct for those. `entry_point` only matters
-- for a plugin that wants `runtime.run_plugin` to actually execute
-- something.

PRAGMA foreign_keys = ON;

ALTER TABLE plugins ADD COLUMN entry_point TEXT;
