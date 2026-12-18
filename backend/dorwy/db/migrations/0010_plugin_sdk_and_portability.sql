-- Dorwy — Migration 0010: Plugin SDK & Portability
-- Implements the persisted half of DORWY Part 15 (Plugin SDK, Extension
-- System, Import & Export Architecture).
--
-- Two independent concerns share this migration because they're both
-- "how does data cross Dorwy's boundary" — one for code (plugins), one
-- for the user's own knowledge (import/export). Neither needs its own
-- migration file's worth of tables on its own.
--
-- PLUGINS ARE DATA, NEVER CODE — same boundary Part 9's own comment
-- draws for automation rules, and for the same reason. This build has
-- no sandboxed runtime to safely execute third-party code in (that's
-- a real subsystem of its own — a WASM host or a subprocess-per-plugin
-- with a fixed, permissioned API — not attempted this pass; see
-- docs/ARCHITECTURE.md). What a plugin registers here is a declarative
-- manifest and a set of capability descriptors — enough for every
-- other system (Command Palette, Automation, Notifications, Health)
-- to know a plugin *exists* and what it *claims* to do, without Dorwy
-- ever handing it a code path to run.

PRAGMA foreign_keys = ON;

-- PLUGINS: one row per installed plugin. `id` is the plugin's own
-- declared identifier (reverse-domain style is recommended, e.g.
-- "com.example.letterboxd-import"), not an autoincrement — a plugin's
-- identity has to survive reinstall/update, and the plugin itself is
-- the one source of truth for what that identity is.
CREATE TABLE IF NOT EXISTS plugins (
    id                     TEXT PRIMARY KEY,
    name                   TEXT NOT NULL,
    version                TEXT NOT NULL,
    description            TEXT,
    author                 TEXT,
    sdk_version            TEXT NOT NULL,
    -- installed: present but not yet enabled (permissions may still be
    -- pending). enabled: running (i.e. its capabilities are live).
    -- disabled: was enabled, turned off (by the user or automatically
    -- after repeated errors — see disabled_reason).
    state                  TEXT NOT NULL DEFAULT 'installed',
    capabilities_json      TEXT NOT NULL DEFAULT '[]',
    permissions_requested_json TEXT NOT NULL DEFAULT '[]',
    permissions_granted_json   TEXT NOT NULL DEFAULT '[]',
    manifest_json          TEXT NOT NULL,
    disabled_reason        TEXT,
    error_count            INTEGER NOT NULL DEFAULT 0,
    installed_at           TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at             TEXT NOT NULL DEFAULT (datetime('now')),
    last_reloaded_at       TEXT
);

-- PLUGIN DATA: a plugin's own settings/state — the "Access Settings"
-- permission in practice. Deliberately its own key/value table rather
-- than rows in the app's `settings` table, so removing a plugin can
-- cleanly drop exactly its own data.
--
-- Deliberately NOT a foreign key to `plugins(id)` — Part 15 says
-- "Every action should preserve user data whenever possible," and
-- `remove_plugin(..., keep_data=True)` (the default) needs to delete
-- the `plugins` row itself while leaving this data in place, so it can
-- be picked back up if the same plugin id is reinstalled later. A
-- cascading FK would force the two to disappear together; plain rows
-- keyed by the plugin's text id let a removal keep exactly the data a
-- user asked to keep, orphaned on purpose rather than by accident.
CREATE TABLE IF NOT EXISTS plugin_data (
    plugin_id  TEXT NOT NULL,
    key        TEXT NOT NULL,
    value      TEXT,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (plugin_id, key)
);

-- PLUGIN CAPABILITIES: the declarative registry other systems read
-- from. A "Command Palette Commands" capability registers rows here
-- with capability_type='command_palette_command' and a config
-- describing the command; the Command Palette lists them alongside
-- built-ins (Part 15: "Users should not distinguish between built-in
-- and plugin commands"). Same pattern for automation triggers/actions,
-- health checks, and every other capability type Part 15 names.
CREATE TABLE IF NOT EXISTS plugin_capabilities (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    plugin_id       TEXT NOT NULL REFERENCES plugins(id) ON DELETE CASCADE,
    capability_type TEXT NOT NULL,
    capability_key  TEXT NOT NULL,   -- unique within (plugin_id, capability_type)
    config_json     TEXT NOT NULL DEFAULT '{}',
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (plugin_id, capability_type, capability_key)
);
CREATE INDEX IF NOT EXISTS idx_plugin_capabilities_type ON plugin_capabilities(capability_type);

-- PLUGIN EVENT SUBSCRIPTIONS: which events (Part 15: EVENT INTEGRATION
-- — "Media Imported", "Rating Changed", ...) a plugin wants to be
-- told about. cli.py's existing dispatch wrappers call
-- plugins.service.dispatch_plugin_event alongside
-- automation.dispatch_event, the same integration point.
CREATE TABLE IF NOT EXISTS plugin_event_subscriptions (
    plugin_id  TEXT NOT NULL REFERENCES plugins(id) ON DELETE CASCADE,
    event_name TEXT NOT NULL,
    PRIMARY KEY (plugin_id, event_name)
);

-- PLUGIN EVENT LOG: append-only record of what a subscribed plugin was
-- told about and when — this build's stand-in for actually invoking
-- plugin code (see the module-level note above). A future real plugin
-- runtime reads its backlog from here instead of needing Dorwy to
-- have kept a live connection to it the whole time.
CREATE TABLE IF NOT EXISTS plugin_event_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    plugin_id    TEXT NOT NULL REFERENCES plugins(id) ON DELETE CASCADE,
    event_name   TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_plugin_event_log_plugin ON plugin_event_log(plugin_id, created_at);

-- PLUGIN ERRORS: "Plugin failures should never crash Dorwy. Disable
-- failing plugins gracefully. Record errors." One row per recorded
-- failure; plugins.service auto-disables after a run of consecutive
-- errors (see PLUGIN_ERROR_DISABLE_THRESHOLD in service.py).
CREATE TABLE IF NOT EXISTS plugin_errors (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    plugin_id    TEXT NOT NULL REFERENCES plugins(id) ON DELETE CASCADE,
    message      TEXT NOT NULL,
    context_json TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_plugin_errors_plugin ON plugin_errors(plugin_id, created_at);

-- ---------------------------------------------------------------------
-- Portability: Import / Export (distinct from Backup, Part 13's
-- `create_backup`/`restore_backup`, which restores a whole installation
-- byte-for-byte — AND distinct from Part 6's `import_runs`, which logs
-- filesystem library scans, not portability packages). Nothing here
-- needs its own table for the export side — an export package is a
-- file on disk, not application state — but every import run is worth
-- a durable record of what actually happened (Part 15: "Users should
-- understand exactly what will happen before importing" implies they
-- should also be able to look back at what *did* happen).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS portability_import_runs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    source_path    TEXT NOT NULL,
    mode           TEXT NOT NULL,   -- merge, replace, skip_existing
    dry_run        INTEGER NOT NULL DEFAULT 0,
    package_version TEXT,
    summary_json   TEXT NOT NULL,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_portability_import_runs_created ON portability_import_runs(created_at);
