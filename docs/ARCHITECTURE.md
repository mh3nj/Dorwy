# Dorwy — Architecture

This document explains how the codebase maps onto the 17-part spec, which
parts of the spec this build actually implements end-to-end, and the
concrete decisions made where the spec left something open. Read this
before extending the app — it's the "why", not just the "what".

## The shape of the system

```
┌─────────────────────────────┐
│  React + TypeScript (src/)  │   Vite dev server / static build
│  — the UI, nothing else     │
└──────────────┬───────────────┘
               │ @tauri-apps/api  invoke("command_name", args)
┌──────────────▼───────────────┐
│  Rust / Tauri v2 (src-tauri/)│   Thin shell: window, packaging,
│  — one #[tauri::command]     │   process spawning. No business logic.
│    per capability            │
└──────────────┬───────────────┘
               │ spawns `python3 -m dorwy.cli`
               │ one JSON object over stdin, one back over stdout
┌──────────────▼───────────────┐
│  Python engine (backend/)    │   All business logic, all SQL.
│  — library, notes, ratings,  │
│    search, settings services │
└──────────────┬───────────────┘
               │
        ┌──────▼──────┐
        │  SQLite file │  one per library (database/, at runtime)
        └─────────────┘
```

Three languages, three clear jobs. Nothing about this is set in stone —
if a future contributor wants to fold the Python layer into Rust
entirely, the CLI's command contract (see `backend/dorwy/cli.py`'s
docstring) is the seam to cut along. Python was chosen for the engine
because it's the strongest ecosystem for exactly what the later parts
of the spec need — Part 6's thumbnailing already leans on Pillow, and
future work (real metadata lookup, plugin scripting) leans the same
direction.

### Why a subprocess instead of a persistent server

Part 2 says: *"Tauri Commands whenever practical. If necessary, a
lightweight local API may be used."* A subprocess-per-call keeps every
Tauri command a straightforward, stateless request/response — no
server lifecycle to manage, no port to bind, nothing to leak if the
app crashes mid-request. The cost is process-spawn overhead per call,
which is fine for the request rates a personal media app produces
(this is not a high-frequency trading system). If profiling ever shows
this mattering, the fix is to swap `python_bridge.rs` for a
long-lived subprocess with a persistent stdin/stdout pipe — the CLI's
JSON contract doesn't have to change, only how Rust talks to it.

## What's implemented end-to-end

These are real, tested, wired-up-through-every-layer features — not
stubs:

| Spec section | Backend | Tauri command | UI |
|---|---|---|---|
| Part 3: Media / hierarchy | `library/service.py`, `library/scanner.py` | `scan_folder`, `list_media`, `get_media` | Sidebar sections, `LibraryView`, `MediaCard` |
| Part 3: Notes (3-level replies) | `notes/service.py` | `add_note`, `list_notes`, `edit_note`, `get_note_revisions`, `restore_note_revision`, `toggle_note_pinned`, `toggle_note_favorite` | `MediaDetailView` → Notes tab (`NoteThread`) |
| Part 3: Ratings (append-only) | `ratings/service.py` | `add_rating`, `get_rating_history`, `get_latest_rating` | `MediaDetailView` → Ratings tab |
| Part 3/4: Timeline | `timeline/service.py` (fed by notes/ratings/bookmarks/watch sessions) | `list_timeline` | `MediaDetailView` → Timeline tab |
| Part 3/4/5: Collections | `collections/service.py` | `create_collection`, `get_collection`, `list_collections`, `add_media_to_collection`, `remove_media_from_collection`, `list_collection_media`, `list_collections_for_media` | `CollectionsView`, `MediaDetailView` → Collections tab |
| Part 3/4: Tags | `tags/service.py` | `tag_media`, `untag_media`, `list_tags_for_media`, `list_all_tags`, `list_media_by_tag` | `TagsView`, `MediaDetailView` → Tags tab |
| Part 3/4: Bookmarks + Continue | `bookmarks/service.py` | `add_bookmark`, `list_bookmarks`, `touch_bookmark`, `list_continue_bookmarks`, `list_all_bookmarks` | `BookmarksView`, `HomeView` → Continue shelf, `MediaDetailView` → Bookmarks tab |
| Part 3: People / cast & crew | `relationships/service.py` | `add_person`, `remove_person`, `list_people_for_media`, `list_media_by_person` | `MediaDetailView` → People tab |
| Part 3: Genres | `relationships/service.py` | `add_genre`, `remove_genre`, `list_genres_for_media`, `list_media_by_genre` | `MediaDetailView` → People tab (genres section), header chips |
| Part 3: Franchises | `franchises/service.py` | `create_franchise`, `get_franchise`, `list_franchises`, `set_media_franchise`, `list_media_by_franchise` | `MediaDetailView` → Overview tab |
| Part 3: Watch history | `watch_history/service.py` | `record_watch_session`, `get_watch_history`, `list_recently_watched` | `MediaDetailView` → "Mark as watched" |
| Part 3: History (audit log) | every mutating service call writes here; `history/service.py` reads | `list_recent_history`, `list_history_for_media` | `HistoryView` |
| Part 3: Attachments | `attachments/service.py` | `add_attachment`, `list_attachments`, `remove_attachment` | `MediaDetailView` → Attachments tab |
| Part 3: Lyrics | `lyrics/service.py` | `add_lyrics`, `get_latest_lyrics`, `list_lyrics` | `MediaDetailView` → Lyrics tab (music media types only) |
| Part 2/4: Search (FTS5) | `search/service.py` | `search_library` | `TopBar` search box |
| Part 3: Settings | `settings/service.py` | `get_setting`, `set_setting`, `all_settings` | `SettingsView`, theme toggle, sidebar collapsed state |
| Part 4: Favorite / Pinned / Completed | `library/service.py` | `toggle_favorite`, `toggle_pinned`, `set_completed` | `MediaDetailView` header |
| Part 4: Left sidebar, top bar, calm layout | — | — | `AppShell`, `Sidebar`, `TopBar` |
| Part 4: Light/dark theme | `settings/service.py` | `get_setting`/`set_setting` | `ThemeContext`, `tokens.css` |
| Part 6: Field confidence, ownership & locking | `metadata/service.py` | `get_field_states`, `set_field_from_user`, `lock_field`, `unlock_field`, `get_field_history` | `MediaDetailView` → Metadata tab (`MetadataPanel`) |
| Part 6: Offline filename guessing | `metadata/filename_parser.py`, called from `library/scanner.py` | (runs inside `scan_folder`) | reflected as "Guessed" confidence badges |
| Part 6: Duplicate detection | `metadata/duplicates.py` | `find_possible_duplicates` | `SettingsView` → Library health |
| Part 6: Verification scan / missing files | `metadata/integrity.py` | `verify_media_files`, `list_missing_media` | `SettingsView` → Library health |
| Part 6: Import log | `metadata/import_log.py`, written by `scan_folder` | `list_import_runs` | `SettingsView` → Library health |
| Part 6: Artwork (posters/backdrops, multiple + favorite) | `artwork/service.py` | `add_artwork`, `list_artwork`, `set_favorite_artwork`, `remove_artwork` | `MediaDetailView` → Metadata tab (`ArtworkPanel`) |
| Part 6: Gallery | `artwork/service.py` | `add_gallery_image`, `list_gallery`, `remove_gallery_image` | `MediaDetailView` → Gallery tab (`GalleryPanel`) |
| Part 6: Thumbnail engine | `artwork/service.py` (Pillow) | `generate_thumbnail` | not yet called from the UI — see below |
| Part 7: Note edit history | `notes/service.py` | `edit_note`, `get_note_revisions`, `restore_note_revision` | `MediaDetailView` → Notes tab (`NoteThread`) |
| Part 7: Pinned vs. Favorite notes | `notes/service.py` | `toggle_note_pinned`, `toggle_note_favorite` | `MediaDetailView` → Notes tab (pinned threads sort first) |
| Part 7: Journal & Memories | `journal/service.py` | `add_journal_entry`, `get_journal_entry`, `list_journal_entries`, `edit_journal_entry`, `get_journal_entry_revisions`, `tag_journal_entry`, `list_tags_for_journal_entry` | `MediaDetailView` → Journal tab (`JournalPanel`) |
| Part 7: Quotes | `quotes/service.py` | `add_quote`, `get_quote`, `list_quotes`, `edit_quote`, `get_quote_revisions`, `toggle_quote_favorite` | `MediaDetailView` → Quotes tab (`QuotesPanel`) |
| Part 7: Favorite scenes | `favorite_scenes/service.py` | `add_favorite_scene`, `get_favorite_scene`, `list_favorite_scenes`, `remove_favorite_scene` | `MediaDetailView` → Gallery tab (`FavoriteScenesPanel`) |
| Part 7: Screenshots | `artwork/service.py` (gallery images with a timestamp) | `add_gallery_image` (`timestamp_seconds`), `toggle_gallery_favorite` | `MediaDetailView` → Gallery tab |
| Part 7: Timeline filtering & color | `timeline/service.py` | `list_timeline` (`event_types`) | backend + Rust + CLI only — no filter UI yet |
| Part 7: Export | `export/service.py` | `export_media_knowledge`, `export_media_knowledge_to_file` | `MediaDetailView` → Overview tab (`ExportPanel`) |
| Part 8: Snapshots (manual + automatic) | `snapshots/service.py` | `create_snapshot`, `get_snapshot`, `list_snapshots`, `compare_snapshots` | `MediaDetailView` → Snapshots tab (`SnapshotsPanel`) |
| Part 8: Automatic snapshot triggers | `library/service.py::set_completed`, `cli.py::_cmd_add_rating` call `snapshots.maybe_create_automatic_snapshot` | (fires inside `set_completed` / `add_rating`) | Snapshots tab shows `trigger` alongside manual ones |
| Part 8: Notification system (categories, priority) | `notifications/service.py` | `list_notifications`, `count_unread_notifications`, `mark_notification_read`, `mark_all_notifications_read` | `TopBar` bell (`NotificationCenter`) |
| Part 8: Notification preferences | `notifications/service.py` | `get_notification_preferences`, `set_notification_preference` | `SettingsView` → Notifications (`NotificationSettingsPanel`) |
| Part 8: Quiet Mode | `notifications/service.py` (one JSON value in `settings`) | `get_quiet_mode`, `set_quiet_mode` | `SettingsView` → Notifications |
| Part 8: Anniversaries | `notifications/service.py::list_anniversaries` (computed on demand, see below) | `list_anniversaries` | `HomeView` → "On this day" (`OnThisDay`) |
| Part 9: Automation rules (trigger/conditions/actions) | `automation/service.py` | `create_automation_rule`, `get_automation_rule`, `list_automation_rules`, `update_automation_rule`, `enable_automation_rule`, `disable_automation_rule`, `delete_automation_rule` | `AutomationView`, `AutomationRuleForm` |
| Part 9: Event dispatch (15 triggers) | `automation/service.py::dispatch_event`, called from `cli.py`'s command wrappers | (fires inside `add_bookmark`, `set_completed`, `_cmd_add_rating`, etc.) | rules fire automatically; no dedicated UI needed |
| Part 9: Rule import/export/duplicate/test | `automation/service.py` | `duplicate_automation_rule`, `export_automation_rule`, `import_automation_rule`, `test_automation_rule` | `AutomationView` (duplicate/export/import), `RuleTester` (test against a real media item) |
| Part 9: Run history | `automation/service.py` | `list_automation_rule_runs`, `clear_automation_rule_runs` | `AutomationView` → run log |
| Part 9: Scheduled rules | `automation/service.py::run_due_scheduled_rules` | `run_due_scheduled_rules` | a real 15-minute polling thread in `main.rs` (`std::thread::spawn`, set up once in `.setup()`) calls this automatically while the app is open; `AutomationView` has no manual "check now" button yet |
| Part 10: Command Palette | `command_palette/service.py` (aliases/favorites/usage/recent items) + `src/lib/commands.ts` (static built-ins) | `add_command_alias`, `remove_command_alias`, `list_command_aliases`, `resolve_command_alias`, `favorite_command`, `unfavorite_command`, `list_favorite_commands`, `record_command_execution`, `list_recent_commands`, `list_frequent_commands`, `record_recent_item`, `list_recent_items` | `CommandPalette` (Ctrl+K / Ctrl+Shift+P), mounted once in `App.tsx` |
| Part 10: Shortcut Manager | `shortcuts/service.py` (defaults + overrides + conflict detection + export/import) | `get_shortcuts`, `set_shortcut`, `reset_shortcut`, `reset_all_shortcuts`, `detect_shortcut_conflicts`, `export_shortcuts`, `import_shortcuts` | `SettingsView` → Keyboard shortcuts (`ShortcutsPanel`) |
| Part 10: Bulk actions | `bulk/service.py` (loops the same single-item calls used everywhere else, per-item success/failure) | `bulk_add_tag`, `bulk_remove_tag`, `bulk_set_favorite`, `bulk_set_pinned`, `bulk_set_archived`, `bulk_add_to_collection`, `bulk_create_snapshot`, `bulk_verify_metadata` | `LibraryView` → Select mode + bulk action bar |
| Part 10: Undo & Redo | `undo/service.py` (two-state log; scoped to favorite/pinned/archived/hidden toggles, tags, collection membership) | `undo`, `redo`, `get_undo_state` | Global `Ctrl+Z` / `Ctrl+Shift+Z` (see `CommandPalette`'s key handler), plus the Undo/Redo palette commands |
| Part 11: Permanent identity (UUIDs) | `identity/service.py` (additive `object_uuids` registry, assigned lazily) | `get_or_create_uuid`, `resolve_uuid` | backend + CLI only — nothing in the UI surfaces a raw UUID yet; see below |
| Part 11: Aliases | `identity/service.py` (`aliases` table, media aliases feed FTS) | `add_alias`, `remove_alias`, `list_aliases` | `BacklinksPanel` (`MediaDetailView` → Links tab) |
| Part 11: Wiki-style links (`[[Title]]`) + backlinks | `identity/service.py` (`find_wiki_links`, `resolve_link`, `sync_references_from_text`) | `resolve_link`, `list_backlinks` | `BacklinksPanel` — resolves and lists what points at the current media |
| Part 11: Custom relationships (knowledge graph) | `identity/service.py` (`object_references`, `relationship_type` beyond `'mentions'`) | `add_relationship`, `remove_relationship`, `list_relationships` | `BacklinksPanel` |
| Part 11: Reference integrity | `identity/service.py` | `validate_references`, `repair_broken_references` | `DiagnosticsView`'s Recovery tab (repair button + a "Preview" action showing what's broken first) |
| Part 11: Soft delete (Trash) | `library/service.py` (`trashed_at` column, independent of `hidden`) | `trash_media`, `restore_media`, `list_trash`, `purge_trashed_media` | `TrashView` (sidebar → Organize → Trash), "Move to Trash" in `MediaDetailView`'s header |
| Part 11: Rename preserves identity | `library/service.py::rename_media` (title changes, id and every reference don't) | `rename_media` | `MediaDetailView`'s inline title edit (hover to reveal a pencil icon) |
| Part 11: Tag merging | `tags/service.py::merge_tags` (repoints every media tagging, alias, and graph edge, then removes the source tag) | `merge_tags` | `TagsView`'s "Merge tags" mode |
| Part 12: Media Profile | `insights/service.py::get_media_profile` (first/last opened, session counts by watch/listen/learn, counts across every knowledge type) | `get_media_profile` | `InsightsPanel` (`MediaDetailView` → Insights tab) |
| Part 12: Rating History trend | `insights/service.py::get_rating_trend` (last rating per calendar year) | `get_rating_trend` | `InsightsPanel` |
| Part 12: Personal Importance Score | `insights/service.py` (`IMPORTANCE_WEIGHTS` — the weights *are* the transparency the spec asks for) | `get_personal_importance_score`, `set_personal_importance_enabled` | `InsightsPanel` — shows the full factor-by-factor breakdown, not just the total |
| Part 12: Activity Timeline | `insights/service.py::get_activity_timeline` (first imported, longest break, most active year/month) | `get_activity_timeline` | `InsightsPanel` |
| Part 12: Learning / Music / Movie Insights | `insights/service.py` (`get_learning_insights`, `get_music_insights`, `get_movie_insights`) | same names | `InsightsPanel` shows whichever fits the item's `activity_category` |
| Part 12: Library / Collection / Tag Insights | `insights/service.py` (extends `stats.get_library_stats` with storage, themes, automation counts; collection/tag rollups) | `get_library_insights`, `get_collection_insights`, `get_tag_insights` | `StatisticsView` (library); `CollectionsView`/`TagsView` (shown when either is opened) |
| Part 12: Report export | `insights/service.py` (Markdown/CSV/JSON; CSV flattens list fields to a count) | `export_insights_report`, `export_insights_report_to_file` | `InsightsPanel`'s export form |
| Part 13: Job Queue (state machine, priority, dependencies) | `jobs/service.py` | `create_job`, `get_job`, `list_jobs`, `pause_job`, `resume_job`, `cancel_job`, `retry_job`, `duplicate_job`, `set_job_priority`, `delete_job`, `clear_finished_jobs` | `JobsView` |
| Part 13: Job execution + resumable Import Library | `jobs/runners.py` (real cooperative pause/cancel for `library_scan` across separate subprocess calls) | `run_job` | `JobsView`'s Run/Pause/Resume/Cancel/Retry buttons |
| Part 13: Job Logs | `jobs/service.py` | `list_job_logs`, `export_job_log`, `delete_job_log` | `JobsView`'s per-job expandable log |
| Part 13: Resource Manager (usage) | `jobs/resources.py::get_resource_usage` (CPU/memory intentionally `null` — see its docstring) | `get_resource_usage` | `ResourceManagerPanel` |
| Part 13: Resource Limits + Power Awareness (config only) | `jobs/resources.py` (reuses the `settings` table) | `get_resource_limits`, `set_resource_limit` | `ResourceManagerPanel` |
| Part 13: Cache Management | `jobs/resources.py` (`assets_dir` is never touched — only `cache_dir`) | `get_cache_breakdown`, `clear_cache` | `ResourceManagerPanel` |
| Part 13: Database Maintenance | `jobs/resources.py` (`PRAGMA integrity_check`, `PRAGMA optimize`, `VACUUM`) | `run_integrity_check`, `optimize_database`, `vacuum_database` | `ResourceManagerPanel` |
| Part 13: Backup & Restore | `jobs/resources.py` (SQLite's own `backup()` API — WAL-safe, unlike a plain file copy) | `create_backup`, `list_backups`, `restore_backup` | `ResourceManagerPanel` |
| Part 13: Rebuild Search Index | `search/service.py::rebuild_search_index` | `rebuild_search_index` (as a job type) | `JobsView`'s Quick Start row |
| Part 14: Health Score & Health Checks (27 checks) | `health/checks.py` (one function per check) + `health/service.py::run_health_check` (aggregation + transparent scoring formula) | `run_health_check`, `get_health_score` | `HealthView` |
| Part 14: Repair Wizard | `HealthView`'s `ONE_CLICK_REPAIRS` map — composes existing commands, never a new repair implementation | (reuses `verify_media_files`, `repair_broken_references`, `clear_cache`, `create_backup`, `run_integrity_check`, and the `rebuild_search_index` job) | `HealthView`'s "Fix this" buttons |
| Part 14: Health History | `health/service.py` (`health_check_runs` table; repairs logged via the existing `history` table) | `list_health_history`, `get_health_history_entry`, `log_health_repair` | `HealthView`'s History section |
| Part 14: Maintenance Profiles & scheduling | `health/service.py` (reuses `settings`, same pattern as Part 13's Resource Limits) | `get_maintenance_profile`, `set_maintenance_profile`, `set_health_check_schedule` | `HealthView`'s profile picker |
| Part 14: Backup Validation | `health/service.py::validate_backup` (opens the backup file for real and runs `PRAGMA integrity_check` against it) | `validate_backup` | backend + CLI only — no UI surface yet; see below |
| Part 14: Health Report export | `health/service.py` (Markdown/CSV/JSON) | `export_health_report` | `HealthView`'s export button |
| Part 15: Plugin Lifecycle | `plugins/service.py` | `install_plugin`, `get_plugin`, `list_plugins`, `enable_plugin`, `disable_plugin`, `update_plugin`, `reload_plugin`, `remove_plugin` | `PluginsView`'s Plugins tab |
| Part 15: Plugin Permissions | `plugins/service.py` (enable requires every requested permission granted; revoking one an enabled plugin needs disables it) | `grant_plugin_permission`, `revoke_plugin_permission`, `list_plugin_permissions` | `PluginsView`'s per-plugin permission checkboxes |
| Part 15: Plugin Data | `plugins/service.py` (deliberately not a foreign key — see `plugin_data`'s own comment in the migration) | `set_plugin_data`, `get_plugin_data`, `list_plugin_data` | backend + CLI only, for a future plugin's own settings page |
| Part 15: Plugin Capabilities & Command Palette integration | `plugins/service.py` (gated by declared capability + required permission) | `register_plugin_capability`, `unregister_plugin_capability`, `list_plugin_capabilities`, `list_plugin_commands` | `PluginsView` shows registered commands; `CommandPalette` also merges them in as ordinary `CommandDefinition`s (converted, not a separate lookalike list) — selecting one now actually runs the plugin's own code via `plugins/runtime.py` |
| Part 15: Plugin Runtime | `plugins/runtime.py` — subprocess-per-plugin, capability-mediated (see that module's own docstring for the full design and explicit non-goals) | `run_plugin_command`; event-triggered runs happen automatically through `cli.py`'s `_dispatch_event`, no separate command | `CommandPalette` (selecting a plugin command); `PluginsView` shows whether a plugin has an `entry_point` to run |
| Part 15: Plugin Events | `plugins/service.py::dispatch_plugin_event` (called from `cli.py`'s `_dispatch_event`, the same integration point `automation.dispatch_event` uses — and, as of `plugins/runtime.py`, the same call that now actually runs each matched plugin's code, not only logs the match) | `subscribe_plugin_event`, `unsubscribe_plugin_event`, `list_plugin_event_subscriptions`, `list_plugin_event_log` | backend + CLI only — event log not surfaced in `PluginsView` yet |
| Part 15: Plugin Error Handling | `plugins/service.py` (auto-disables after 5 consecutive errors, notifies via the existing `notifications` system) | `log_plugin_error`, `list_plugin_errors`, `clear_plugin_errors` | `PluginsView`'s error count + log |
| Part 15: Import / Export | `portability/service.py` (media-centered packages; merge/replace/skip_existing; dry-run preview shares planning logic with the real import) | `build_export_package`, `export_package_to_file`, `preview_import`, `import_package`, `list_portability_import_runs` | `PluginsView`'s Import & Export tab |
| Part 15: Archive Mode | `portability/service.py::export_archive` (reuses `export/service.py`'s Markdown renderer per media item) | `export_archive` | `PluginsView`'s Import & Export tab |
| Part 16: Safe Mode | `settings/service.py` (a plain setting, checked directly by `automation.dispatch_event`, `plugins.dispatch_plugin_event`, `jobs.create_job`) | `get_safe_mode_status`, `enable_safe_mode`, `disable_safe_mode` | `DiagnosticsView`'s Overview tab toggle |
| Part 16: Database / Search / Plugin / Theme / Workspace / Automation / Health Validation | `diagnostics/service.py` (each a real, read-only check — see that module's own docstring) | `validate_database`, `validate_search_index`, `validate_plugins`, `validate_themes`, `validate_workspaces`, `validate_automation`, `validate_health`, `run_diagnostics` | `DiagnosticsView`'s Diagnostics tab |
| Part 16: Simulation Mode | `diagnostics/service.py` (each wraps an existing dry-run-capable function — `preview_import`, `test_rule`, `validate_references`, or a pure read) | `simulate_export`, `simulate_import`, `simulate_automation_rule`, `preview_repair_broken_references` | Import & Export's own preview, Automation's rule tester, and a "Preview" button next to Recovery's reference-repair action; `simulate_export`/`simulate_automation_rule` have no dedicated UI of their own since each already has a fuller real one elsewhere |
| Part 16: Benchmarks | `diagnostics/service.py` (search/database against real read-only queries, thumbnail against a synthetic in-memory image, metadata against pure filename parsing — never real media) | `benchmark_search`, `benchmark_database`, `benchmark_thumbnail`, `benchmark_metadata`, `run_benchmarks` | `DiagnosticsView`'s Benchmarks tab |
| Part 16: Diagnostic Snapshot | `diagnostics/service.py::generate_diagnostic_snapshot` (counts and versions only — see its own docstring for what's deliberately excluded) | `generate_diagnostic_snapshot`, `export_diagnostic_snapshot` | `DiagnosticsView`'s Overview tab |
| Part 16: Recovery Center & Recovery History | `diagnostics/service.py::run_repair` (calls existing functions directly, never through the job queue, so repairs work while Safe Mode is active) + `settings.reset_configuration`/`reset_theme` | `run_repair`, `list_recovery_history`, `reset_configuration`, `reset_theme` | `DiagnosticsView`'s Recovery tab |
| Part 16: Log Viewer | `logs/service.py` (a general severity-leveled log distinct from `history`/`plugin_errors`/`automation_rule_runs.error` — fed by `jobs.fail_job`, `plugins.log_plugin_error`, `automation.dispatch_event`/`run_due_scheduled_rules`, and `cli.py`'s own uncaught-exception handler) | `list_logs`, `list_log_components`, `clear_logs`, `export_logs` | `DiagnosticsView`'s Logs tab |
| Part 17: Version History | `migration/service.py::get_version_info` (application/database/plugin-SDK/export-format/configuration versions, one place) | `get_version_info`, `list_migration_history` | `DiagnosticsView`'s Version tab |
| Part 17: Migration Preview & Automatic Backup | `migration/service.py` (compares `db/migrator.py`'s applied vs. available migrations; the explicit flow, not the silent one every launch already runs — see `db/connection.py::ensure_library`) | `preview_migration`, `run_migration_with_backup` | `DiagnosticsView`'s Version tab |
| Part 17: Migration Report & History | `migration/service.py` (reuses Part 16's `recovery_history` table — one more `action_type`, not a new table) | `list_migration_reports` | `DiagnosticsView`'s Version tab |
| Part 17: Rollback | `migration/service.py::explain_rollback` (honestly not supported — see its own docstring for why, and what to do instead) | `explain_rollback` | `DiagnosticsView`'s Version tab |
| Part 17: Plugin API Versioning | `migration/service.py::check_plugin_compatibility` (optional `min_dorwy_version`/`max_dorwy_version` manifest keys; warnings, never hard failures) | `check_plugin_compatibility` | backend + CLI only — no dedicated UI; a natural fit for `PluginsView`'s install flow in a future pass |
| Part 17: Export Format Versioning | `portability/service.py::build_export_package` (now also stamps `dorwy_version` and `schema_version` alongside the existing `dorwy_export_version`) | `export_package_to_file`, `build_export_package` | `PluginsView`'s Import & Export tab (same commands Part 15 already wired) |
| Part 17: Deprecation Policy | `migration/service.py` (`DEPRECATED_SETTINGS`, empty by design — see its own docstring for why an empty registry is still a real, tested mechanism) | `list_deprecated_settings_in_use` | backend + CLI only — nothing to show the user until something is actually deprecated |
| Part 17: Future Media Types | `migration/service.py::list_known_media_types` (`media.media_type` was never a fixed enum — this just reports what's in use) | `list_known_media_types` | backend + CLI only |
| Part 17: Migrating From Other Tools | `importers/letterboxd.py` (Letterboxd only — see this module's own docstring for why that tool specifically, and its "matching, timestamps, one deliberate exception" sections for exactly what's imported and how) | `preview_letterboxd_import`, `import_letterboxd` | `PluginsView`'s Import & Export tab |

Eleven real integration points feed the notification feed today: adding a
bookmark, pinning a note, adding a top-level note vs. a reply
(`comments` vs. `replies`), a journal entry, a favorite scene,
favoriting a quote, creating a snapshot, a scan finishing
(`import_finished`, plus `metadata_review` when it found unclassifiable
files and `artwork_missing` since a plain filesystem scan has no source
for artwork), and a plugin auto-disabling itself after repeated errors
(`plugin_errors`, Part 15). `history_events` exists as a category — the
audit log itself has notified nothing yet since every history-worthy
action already has its own more specific category above.

Every backend piece in that table has a passing test in `backend/tests/`
— run `PYTHONPATH=backend python3 -m unittest discover -s backend/tests`
to see all 674 pass. Every command name is cross-checked — by
`scripts/check_command_wiring.py`, not just by eye — to match exactly
across `cli.py`'s effective command set (the static `COMMANDS` registry
plus the three artwork commands added dynamically in `main()` — see
"Why artwork commands are wired differently" below), every
`#[tauri::command]` defined in `commands.rs`, every command registered
in `main.rs`'s invoke handler, and `lib/tauri.ts`'s `invoke()` calls —
302 commands wired end to end in every direction, zero gaps as of this
pass. Run the script yourself with `python3 scripts/check_command_wiring.py`
after adding a new command; it's a static regex check, not a real
compile, but it does its one job reliably and needs no Rust toolchain
or `npm install` to run. The script only checks that every *Rust*
command has a matching Python one, though — not the reverse, which is
exactly how Part 15's `list_import_runs`/`COMMANDS`-dict-collision bug
slipped past it (see Part 15's own scope notes below for the story and
the regression test now guarding against it). Two gaps *were* found
and closed while adding this cross-check for Part 9's larger command
surface, both now covered by the same script so they can't quietly
come back:

- `set_favorite`, `set_pinned`, `set_archived` and `set_hidden` existed
  in the Python service layer (used internally by the automation
  engine's idempotent actions) and in `lib/tauri.ts`, but had no
  `#[tauri::command]` in `commands.rs` — calling them from the UI
  would have failed at runtime with "command not found". Added
  alongside `toggle_favorite`/`toggle_pinned` in `commands.rs`
  and registered in `main.rs`.
- `AutomationView` and `AutomationRuleForm` were fully built (backend,
  commands, and UI component) but never imported or routed to from
  `App.tsx` — the sidebar's "Automation" entry fell through to the
  generic "Coming soon" placeholder. `App.tsx` now renders
  `AutomationView` for that key.

### Why artwork commands are wired differently

`add_artwork`, `add_gallery_image` and `generate_thumbnail` are the one
part of the CLI contract that isn't a plain 1:1 passthrough: they need
to know *where on disk* to copy a file to, which none of the other 111
commands do. Rather than adding an `assets_dir`/`cache_dir` field to
every request, `cli.py`'s `main()` derives both from `db_path` (each
library keeps its own `assets/` and `cache/` folders alongside its
database — Part 5: "each with own... artwork") and only injects them
into those three commands. See the module docstring in `cli.py` and
`test_cli.py::test_artwork_commands_derive_assets_and_cache_dirs_from_db_path`
for the exact contract.

### Displaying local images: the asset protocol

Posters, backdrops and gallery images live as real files under each
library's `assets/` folder — but a Tauri webview can't load a raw
filesystem path in an `<img src>`. `tauri.conf.json` enables Tauri's
asset protocol and scopes it to `$APPDATA/libraries/*/assets/**` and
`.../cache/**`; the frontend's `src/lib/assets.ts` wraps
`convertFileSrc()` so every place that renders a local image
(`MediaCard`, `ContinueCard`, `MediaDetailView`'s header, `ArtworkPanel`,
`GalleryPanel`) goes through one helper instead of guessing.

**Two things remain manual by design, not by oversight:**

- **Thumbnail generation isn't called automatically.** `generate_thumbnail`
  works and is tested (Pillow, resized into `cache/thumbnails/`,
  idempotent unless `force`d), but nothing in the UI calls it yet —
  today's `<img>` tags load full-size artwork directly. Wiring it in is
  a matter of calling it before rendering a grid of `MediaCard`s, not a
  design gap.
- **Adding artwork takes a typed path, not a native file picker.**
  `add_artwork`/`add_gallery_image` expect `source_path` to already be a
  path on disk — the intended flow is `@tauri-apps/plugin-dialog`
  handing one back from a native "Choose File" dialog. That plugin
  isn't part of this build (it's an extra Cargo + npm dependency this
  sandbox has no network access to verify compiles), so `ArtworkPanel`
  and `GalleryPanel` use a plain text input as a stand-in. Drag-and-drop
  and paste-from-clipboard both need raw bytes over the wire instead of
  a path, which is a bigger follow-up than swapping in the dialog
  plugin.

## What's scaffolded but not wired up

The full database schema (eleven migrations: `0001_initial.sql` through
`0011_diagnostics_and_recovery.sql`) covers every entity in Part 3,
the structural half of Part 6, and Parts 7–17 — Part 17 needed no new
migration of its own; it reuses Part 16's `recovery_history` table for
migration reports and `db/migrator.py`'s existing `schema_migrations`
table for history, one more proof that "future changes shouldn't
require redesigning existing systems" (Part 17's own words) was
already true by the time Part 17 arrived. At this point
everything in it has a service module — what's left is UI surface,
not schema or logic:

- **Themes** (the `themes` table + `themes/*.json` packages) — seeded
  as static JSON files and consumed directly by `tokens.css`; nothing
  reads them from the database yet, so a user can't add a custom
  theme without editing CSS. Loading `themes` table rows into
  `ThemeContext` at startup is the natural next step.
- **Thumbnail generation in the UI** — see above.
- **Native artwork file picker** — see above.
- **A manual "check scheduled rules now" button** — `main.rs`'s
  15-minute polling thread already calls `run_due_scheduled_rules`
  automatically; there's just no UI button to trigger a check on
  demand for testing or immediate use. See Part 9's scope notes below
  for the fuller (and corrected) picture.

Closed in a follow-up pass, kept here as a record of what changed:
rename, tag-merge, and reference-integrity now all have real UI
(`MediaDetailView`'s inline rename, `TagsView`'s merge mode, a
preview step added to the Recovery Center's reference repair);
Collection and Tag Insights render when either is opened; Backup
Validation has a button next to every backup; export/import scope
selection lets you pick specific media and collections instead of
always exporting everything; plugin-supplied Command Palette entries
now merge into the real palette as ordinary `CommandDefinition`s; and
the Log Viewer's level filter is multi-select (`list_logs`'s `level`
param now accepts a single level, a list, or `None`).

Follow the same pattern as `backend/dorwy/notes/` or
`backend/dorwy/metadata/` to add any of these: a `service.py` with
plain functions taking a connection first, a matching entry in
`cli.py`'s `COMMANDS` dict, a `#[tauri::command]` in `commands.rs`, a
function in `src/lib/tauri.ts`, and a UI hook-up.

## What's out of scope for this pass

**Within Part 8**, two pieces are deliberately not attempted, not
overlooked:

- **Overlay Mode / lyric overlays** — Part 8 describes bookmarks,
  notes and lyrics appearing subtitle-style *during playback*. Dorwy
  delegates playback entirely to external players (mpv, VLC,
  MusicBee, ...) and never embeds one (Part 2: MEDIA STORAGE), so
  there's no window of Dorwy's own left to draw an overlay on top of.
  Doing this for real would mean either screen-capturing and
  compositing over another application's window (fragile, extremely
  OS-specific, and arguably hostile to whatever player is running) or
  building a player of Dorwy's own (a direct contradiction of the
  "never duplicate playback" philosophy in Part 2). This is a genuine
  open design question the spec doesn't resolve, not a gap in this
  implementation.
- **Scheduled, pushed notifications — now built.** Smart Reminders,
  Anniversaries surfaced *on* the day, and a Daily Digest all used to
  read as "something runs on a timer and produces a notification
  without the user asking first," and this note used to say that was
  out of scope. It no longer is: `notifications/digest.py`'s
  `run_daily_digest` is called every 15 minutes from the same
  background thread (`std::thread::spawn` in `main.rs`'s `.setup()`)
  that already drives Part 9's scheduled automation rules, gated by a
  `daily_digest_last_run_date` setting so it actually fires once a
  day, not every 15 minutes. It composes two things: anniversaries
  (`notifications.list_anniversaries`, unchanged, now also tracking
  `rated` alongside `added`/`watched`/`completed`/`favorited`) and
  journal memories (`notifications.list_journal_memories`, new — "on
  this day" for `journal_entries`, falling back to `created_at` when
  an entry has no explicit `entry_date`). The Settings view's
  "Reminders" panel (`RemindersPanel.tsx`) has the on/off toggle
  (`daily_digest_enabled`) plus a "Check digest now" button that calls
  the same command with `force: true` — bypassing the once-a-day gate
  without bypassing the enabled check, the same relationship
  `run_due_scheduled_rules`'s manual button has to individual rules'
  own `enabled` flags.

**Within Part 9**, one piece used to be listed here as deliberately
not attempted for the same reason — it wasn't, and the claim was
wrong: **scheduled rules** (a rule whose trigger is `"schedule"`
rather than an event) have a fully working backend —
`run_due_scheduled_rules` evaluates conditions and runs actions
correctly, and it's tested — *and* `main.rs` genuinely calls it on a
timer: a background thread spawned once in `.setup()`, checking every
15 minutes for as long as the app is open. Coarse-grained on purpose —
`is_schedule_due` compares elapsed time since a rule's `last_run_at`
against its frequency, not a to-the-second cron — and a rule missed
because the app was closed simply runs next time it's open and due,
rather than trying to catch up on every occurrence it missed while
closed. The one real gap: no manual "check now" button exists in
`AutomationView` — testing a scheduled rule today means either waiting
up to 15 minutes or calling `run_due_scheduled_rules` from the raw CLI
contract directly. Event-triggered rules (the other 14
triggers) don't have this limitation; they fire the moment `cli.py`
dispatches the event, no scheduler required.

**Within Part 10**, the palette, shortcuts, bulk actions and undo/redo
are all real — but a few pieces named in the spec are deliberately
narrower than the full ask:

- **Workspace Layouts — now built.** "Recent Workspaces" and "Switch
  Workspace" used to be listed here as unbuilt (no `workspaces` table
  existed). Migration 0012 added one, `workspaces/service.py` has full
  CRUD plus `switch_workspace` (applies a saved layout's
  `sidebar_collapsed`/`thumbnail_size` to live settings), and "Recent
  Workspaces" reuses the existing `command_palette.record_recent_item`
  mechanism rather than a second tracking table. `switch_workspace`'s
  default shortcut (`shortcuts/service.py`) now has something real
  behind it. Deliberately still narrow, though: a workspace only
  captures `sidebar_collapsed` and `thumbnail_size`, not every
  `settings` key — see migration 0012's own comment for why `theme`
  and `default_sorting` stay global instead of per-workspace. The UI
  is `WorkspacesPanel.tsx`, in Settings.
- **Undo/redo scope** — covers favorite/pinned/archived/hidden
  toggles, tagging, and collection membership: everything that's
  cleanly, safely reversible on its own. Notes already have real edit
  history and restore (Part 7) rather than a blind undo, and ratings
  are append-only by design (Part 3) — both are arguably *more*
  honest than a generic reverse-the-last-write would be, so they're
  not duplicated here. Deleting a rule, a collection, or a media item
  outright isn't covered either.
- **Global shortcuts** — `CommandPalette`'s key handler dispatches the
  ones that make sense from anywhere regardless of what's on screen:
  opening the palette itself, Undo, Redo, and the two current-media
  toggles. The rest of `get_shortcuts()`'s bindings (Create Note, Open
  Timeline, Import Folder, ...) are real, editable, and shown in
  Settings, but firing all of them globally — most only make sense in
  a specific view — is future wiring, not a missing feature of the
  shortcut system itself.
- **Drag & Drop** and **Productivity Mode** (the compact-UI toggle) are
  pure frontend/UI concerns with no backend to speak of; neither is
  built yet.
- **Full accessibility pass** (screen-reader labeling throughout,
  focus trapping in the palette, high-contrast mode) — the palette and
  bulk bar use semantic roles and `aria-label`s where it was
  straightforward, but a real audit hasn't happened.

**Within Part 11**, the identity system, wiki-links, backlinks, custom
relationships, and soft delete are all real and tested — but a few
pieces are deliberately narrower than the full ask:

- **Rename and merge got real UI in a follow-up pass** —
  `rename_media` (title changes, identity doesn't) is now editable
  inline from `MediaDetailView`'s title (hover to reveal a pencil
  icon), and `tags/service.py::merge_tags` (repoints every tagging,
  alias, and graph edge before removing the duplicate) is now
  `TagsView`'s "Merge tags" mode — pick a source, then a target, with
  a confirmation step naming exactly what will move.
- **Reference-integrity repair is now in the Recovery Center** —
  `resolve_uuid`, `validate_references`, and `repair_broken_references`
  all work and are tested; `repair_broken_references` is one of
  `DiagnosticsView`'s Recovery tab buttons, with a "Preview" action
  (calling `validate_references`) that shows exactly what's broken
  before you run it. There's still no dedicated settings panel the way
  Part 6's duplicate/missing-file checks got one in
  `LibraryHealthPanel` — the Recovery Center absorbed this instead,
  which is arguably the more natural home given Part 16's own "Users
  should always know what actions were performed" framing.
- **Wiki-link syntax isn't yet suggested while typing** — `[[Title]]`
  in a note, journal entry, or quote is parsed and turned into real
  backlinks the moment it's saved (`sync_references_from_text`, wired
  into every one of those save paths), but there's no autocomplete
  popup while typing the brackets. You have to know the exact title.
- **Soft delete is scoped to media** — the migration's own comment
  explains why: retrofitting collections, notes, and every other
  entity type to a trash/restore lifecycle in the same pass this
  covered media would have doubled Part 11's surface area for a
  pattern that's identical once established. Those keep their existing
  hard-delete commands for now.

**Within Part 12**, every insight is a real, tested, on-demand
aggregation over primary data — this migration added zero new tables,
because the spec's own philosophy ("never store values that can be
recalculated") meant there was nothing that needed persisting. Two
scope decisions worth naming:

- **Collection and Tag Insights UI** — `get_collection_insights` and
  `get_tag_insights` both work and are tested (including the fix
  found while testing them: watch time now correctly rolls up from a
  series' episodes or a course's lessons into the collection that
  contains the series/course itself). `CollectionsView` and `TagsView`
  now both call them, shown when a collection or tag is opened.
- **CSV export flattens list-valued fields to a count** — a rating
  history or an activity log doesn't fit one spreadsheet row honestly;
  `format="json"` is what actually preserves that detail. This is a
  deliberate shape decision, not a missing feature.

**Within Part 13**, the architectural honesty is the scope note: this
backend is a subprocess invoked fresh per Tauri command (see `cli.py`'s
module docstring), not a persistent daemon. That shapes everything —

- **"Background" mostly means "tracked and logged," not literally
  concurrent.** Most job types (`verify_media_files`,
  `rebuild_search_index`, `optimize_database`, `database_backup`, ...)
  run start-to-finish within a single `run_job` call — real, tested,
  and fully visible in the Job Manager, but not interruptible mid-call
  because nothing else is running at the same time to interrupt them
  with. `library_scan` is the one job type built to be genuinely
  chunked and resumable across *separate* calls, matching Part 13's
  own flagship "Import Library" example — see `jobs/runners.py` and
  `library/scanner.py`'s `progress_callback` contract. Pausing it from
  the Job Manager while a second scan of the same folder is in flight
  is a real, tested cross-call interruption, not state-machine theater.
- **CPU and memory usage are honestly `null`.** `jobs/resources.py`'s
  module docstring explains why: by the time a number from this
  subprocess reached the frontend, the process that measured it would
  already have exited. That data belongs on the Rust side, which
  actually persists for the app's lifetime — not implemented this
  pass.
- **Power Awareness is configuration only.** `pause_heavy_jobs_on_battery`
  and friends are real, stored, toggleable settings — but nothing
  enforces them. Detecting battery state or "media is currently
  playing" needs a persistent process to watch for, which is the same
  gap as the CPU/memory point above.
- **Workspace Layouts now exist** (Part 10's note has the details) —
  nothing job-related changes here, since a workspace switch is a
  synchronous settings write, not something that needs the job system
  at all.
- **A real gap found on audit: restoring a backup didn't refresh
  anything.** `restore_backup` genuinely overwrites the database file
  on disk, but every other view's in-memory state (media list,
  collections, everything already loaded) was read from the database
  *before* the restore and had no way of knowing it should re-read —
  the person would restore successfully and then keep looking at
  stale data with no indication anything needed refreshing.
  `ResourceManagerPanel`'s restore flow now shows a brief notice and
  reloads the window immediately after a successful restore, so the
  rest of the app actually reflects what was just restored.

**Within Part 14**, all 27 health checks are real and tested — the
scope notes here are narrower than most parts':

- **Backup Validation now has a button.** `validate_backup` opens a
  backup file for real, runs `PRAGMA integrity_check` against it, and
  confirms it actually contains library data — it doesn't just check
  the file exists. `ResourceManagerPanel` now has a "Validate" button
  next to every backup in the list, showing a "Valid (N items)" or
  "Issues found" chip inline once you run it.
- **Scheduled health checks aren't wired to a timer, but not because
  of an infrastructure gap** — an earlier version of this note claimed
  "no persistent process to fire a timer from," which turned out to be
  false everywhere else it was claimed too (see Part 9's own corrected
  scope note): `main.rs` already runs a real background thread while
  the app is open. `"only_on_startup"` and `"only_on_demand"` are the
  two schedule values this build can actually act on today (a
  frontend calling `run_health_check` once on mount is a real,
  implementable trigger); `"daily"`/`"weekly"`/`"monthly"` are stored
  preferences with nothing enforcing them yet — genuinely unwired, but
  wiring them would mean extending the existing polling thread's
  15-minute check with a "has enough calendar time passed" condition,
  not building new infrastructure.
- **The Repair Wizard is deliberately scoped to one-click-safe
  repairs.** Six of the ~15 possible `repair_action` values
  (`verify_media_files`, `repair_broken_references`, `clear_cache`,
  `create_backup`, `run_integrity_check`, and `rebuild_search_index`
  as a job) need no further input, so `HealthView` wires them to a
  "Fix this" button. The three `merge_*` repairs need two specific
  target ids each — the health check only knows *that* two tags
  collide, not which one should absorb the other — so those checks
  point at Tags/Collections/People instead of guessing.
- **Automation rule validation covers structural problems, not
  cycles.** It catches malformed JSON, empty action lists, and actions
  referencing a deleted collection — genuinely useful — but detecting
  rules that could recursively trigger each other is what the
  automation engine's own runtime loop-safety limits (Part 9) already
  guard against at execution time; duplicating that as a *static*
  pre-check wasn't attempted this pass.

**Within Part 15**, the Plugin SDK and Import/Export/Archive both
shipped as real, tested subsystems — but each drew one deliberate,
documented line:

- **Plugins are data first, code second — and now, for a plugin that
  asks for it, code too.** Every function in `plugins/service.py` is
  real: manifest validation, the full install/enable/disable/update/
  reload/remove lifecycle, permission grant/revoke (with an invariant
  enforced both ways — enabling requires every requested permission
  already granted, and revoking a permission an enabled plugin still
  needs disables it immediately), declarative capability registration
  gated by both "did this plugin's manifest actually declare this
  capability" and "does registering it require a permission this
  plugin doesn't have," an event bus that automation rules and plugins
  now both dispatch through via one shared `cli.py` integration point
  (`_dispatch_event`), and error tracking that auto-disables a plugin
  after five consecutive failures with a calm in-app notification.
  `plugins/runtime.py` (migration 0013's `entry_point` column is the
  one schema piece it needed) is what used to be missing here: a
  subprocess-per-plugin model where the plugin process is handed one
  JSON request on stdin and must answer with one JSON response on
  stdout, never a live database connection or a callback into Dorwy's
  own functions. Every effect it wants — a notification, a timeline
  event, its own stored key/value data — is *proposed* as an "action"
  in that response; `run_plugin` is the only code that actually
  executes one, and only after re-checking it against the same
  capability-declared-and-permission-granted gate
  `register_capability` already enforced (see that module's own
  docstring for the full contract and, importantly, what it does
  *not* provide — this is API-level sandboxing, not OS-level
  containment; a plugin's process can still do anything its own OS
  permissions allow, the guarantee is narrower but real: it can't
  reach Dorwy's database except through that one gated action list).
  `plugins/examples/hello-world/` is a complete, working reference
  plugin exercising the whole path end to end. What's still true from
  before: `list_capabilities` telling every other system what a
  plugin *claims* to provide was always useful on its own (a plugin
  with no `entry_point` at all — a pure theme, say — is still entirely
  valid), and this runtime didn't change that model, only completed
  it. What's still genuinely not attempted: OS-level sandboxing itself
  (a real WASM host, or launching each plugin in a container with
  actual resource limits) — a substantial subsystem of its own, and a
  different, harder problem than the capability-mediation this runtime
  provides.
- **Artwork is the only file type a package bundles.** Posters and
  backdrops are Dorwy's own copied-in data (Part 6), so they're
  genuinely worth carrying across libraries — a package records them
  as a path relative to `assets_dir`, bundles the actual file into the
  `.zip`, and on import extracts it into the *target* library's own
  `assets_dir` before rewriting the new media row's `poster_path` to
  point there (never the stale source-machine path). Attachments and
  source media files are both reference-only in this codebase already
  (Part 2/Part 3: "only ever stores a path to it") and stay that way
  on import — a package carries the path, not the bytes, matching how
  the rest of the app already treats them.
- **Metadata field states export but don't re-import.** A package
  records each media item's field confidence/ownership/lock state
  (Part 6) for archival completeness, but `import_package` doesn't
  attempt to replay it onto a matched or newly-created item — doing
  that correctly means deciding how an imported field's confidence
  should compare to a pre-existing one, which is a real design
  question (not a technical gap) worth its own pass rather than a
  guess.
- **Import conflict resolution is media-centered, not universal.**
  `merge`/`replace`/`skip_existing` all key off matching a package's
  media items to the target library's (by UUID first, then an exact
  title + media_type match) — collections match by name, automation
  rules always import fresh and disabled (Part 9's own
  `import_rule` already does this — an imported rule referencing a
  `collection_id` that doesn't exist on the target library would be
  actively harmful running unattended). Sub-entities (notes, quotes,
  journal entries, bookmarks, attachments) dedupe against an exact
  content match so re-importing the same package twice doesn't pile up
  duplicates; ratings and snapshots are treated as history (Part 3/
  Part 8's own append-only philosophy) and always added, since a
  duplicate data point in an honest history is harmless where a
  duplicate note is just noise.
- **The one real bug this part's own build caught: a silent `COMMANDS`
  dict key collision.** `list_import_runs` was already Part 6's name
  for the metadata scan log; a new portability command reused it, and
  Python dict literals don't error on a duplicate key — they just keep
  the last one, silently deleting the first with no traceback
  anywhere. `scripts/check_command_wiring.py` didn't catch it either
  (it verifies every *Rust* command has a matching Python one, not the
  reverse). Renamed to `list_portability_import_runs`, and
  `test_cli.py` now has a permanent `ast`-based test
  (`TestCommandsDictHasNoDuplicateKeys`) that parses the `COMMANDS`
  dict literal itself and fails on any duplicate key, regardless of
  which two commands collide next — verified to actually catch the
  bug class by deliberately reintroducing one and watching it fail.
- **A second, unrelated bug surfaced by finally having a real
  TypeScript compiler available.** `node`/`npm` were installable in
  this session (unlike Parts 1–14's environment), so `npm install` and
  a full `npx tsc --noEmit` ran for real for the first time. It found
  that `EmptyState`'s `icon` prop type was one field too narrow
  (`size?: number` / `strokeWidth?: number`, where lucide-react's own
  icon components allow `size?: string | number` /
  `strokeWidth?: string | number`) — a pre-existing bug from Parts
  1–14, not something Part 15 introduced, but one that was silently
  breaking every empty-state screen in the app. Fixed in
  `EmptyState.tsx` and `Sidebar.tsx`'s own icon map (same narrow type,
  same fix) — a type-only change, zero runtime behavior difference,
  confirmed by the error disappearing across every affected file, not
  just the new ones. Two unrelated, pre-existing issues remain and
  were deliberately left alone as out of Part 15's scope:
  `AutomationRuleForm.tsx`'s schedule-frequency `<select>` has a real
  type mismatch (Part 9), and `tauri.ts` has four stale unused type
  imports (`ActivityCategory`, `ImportanceFactor`, `LinkMatch`,
  `ReferenceSyncReport`).
- **Two real bugs found on a later audit pass, both in the import
  path, one of them a genuine security issue.** `import_package`
  extracted a zip package's `assets/...` members straight to
  `assets_dir / name[...]`, with no check that the result actually
  stayed under `assets_dir` — a member name like
  `assets/../../../.ssh/authorized_keys` (the classic "Zip Slip"
  pattern) would write outside it entirely. The same missing check
  existed a second way, independent of zip extraction: `_create_media`
  built `poster_path`/`backdrop_path` straight from a manifest's
  `poster_asset`/`backdrop_asset` fields, so even a plain, uncompressed
  `.json` package (no zip at all) could plant an arbitrary path into
  the database. Both share one fix now — `_resolve_within`, a single
  "does this stay inside assets_dir" check — applied at both sites
  with different failure modes: the zip-extraction guard
  (`_safe_extract_target`) raises and aborts the import, since writing
  a file is a real action worth stopping over; the manifest-field
  guard (`_safe_asset_path`) just leaves the field unset, since
  recording a path string isn't itself a write and one bad field
  shouldn't sink an otherwise-fine import. Covered by
  `MaliciousPackageTests` in `test_portability.py`, each proven to
  actually fail without its fix before being fixed. A smaller, unrelated
  find in the same pass: `preview_import` never closed the
  `zipfile.ZipFile` it opened on the dry-run path — `import_package`
  always has, `preview_import` just didn't (`ZipHandleHygieneTests`).

**Within Part 16**, Safe Mode, the Diagnostics Center, Simulation
Mode, Benchmarks, the Diagnostic Snapshot, the Recovery Center, and
the Log Viewer all shipped as real, tested systems — composed almost
entirely from functions that already existed elsewhere in the
codebase (`resources.py`, `search/service.py`, `identity/service.py`,
`health/service.py`, `automation/service.py`, `portability/service.py`)
rather than duplicating them. A few deliberate, documented lines:

- **Safe Mode quiets effects, not state.** Enabling it doesn't disable
  a single plugin or automation rule — `is_safe_mode_active` is
  checked directly inside `automation.dispatch_event` and
  `plugins.dispatch_plugin_event`, so an already-enabled rule or
  plugin simply stops receiving events, and reverts the instant Safe
  Mode turns back off. `jobs.create_job` refuses outright instead.
  Recovery Center tools deliberately never go through any of those
  three chokepoints — they call `resources.py`/`search.py`/`identity.py`
  functions directly — which is exactly what keeps them working *while*
  Safe Mode is active; that's the whole reason Safe Mode opens into the
  Recovery Center rather than leaving the user stuck.
- **The Diagnostics Center's checks are read-only by construction, not
  by discipline.** Every `validate_*` function only ever runs `SELECT`
  queries or reads static files (`themes/*.json`) — there's no code
  path in any of them that writes. `validate_workspaces` used to
  return a `not_applicable` placeholder here (no `workspaces` table
  existed); now that one does, it checks each saved layout's
  `sidebar_collapsed`/`thumbnail_size` against the same value sets
  `settings.py` itself accepts, and still never writes.
- **Simulation Mode is four thin wrappers, not four new dry-run
  engines.** `simulate_import` is `portability.preview_import`,
  `simulate_automation_rule` is `automation.test_rule` (Part 9's own
  rule tester), `preview_repair_broken_references` is
  `identity.validate_references` — the "find" half of a function whose
  "fix" half already existed as a separate call. Reusing the real dry
  run a feature already had means Simulation Mode can never drift out
  of sync with what actually happens when you're not simulating.
- **Benchmarks never touch real data.** Search and database benchmarks
  run genuine read-only queries (they need the real index and the real
  table to mean anything), but thumbnail generation times a synthetic
  1200×1800 image built in a throwaway temp directory, and metadata
  parsing times a fixed list of sample filenames — never an actual
  media file, matching Part 16's own "Benchmarks should never modify
  user data" to the letter rather than just avoiding writes.
- **The Diagnostic Snapshot excludes personal content by construction,
  not by field-by-field review.** Every value in it is a count, a
  version string, or a status — there's no code path that could pull
  in a note's text or a media title, so nothing needed redacting after
  the fact (verified by a test that serializes a real snapshot and
  greps for content that should never appear in it).
- **The Log Viewer is a fourth log, on purpose.** `history` (user
  actions), `plugin_errors` (Part 15), and `automation_rule_runs.error`
  (Part 9) each already tracked failures in their own domain; rather
  than replacing them, `logs/service.py` is a general, severity-leveled
  record that a handful of real call sites *also* write to —
  `jobs.fail_job`, `plugins.log_plugin_error`,
  `automation.dispatch_event`'s and `run_due_scheduled_rules`'s own
  failure paths, and `cli.py`'s own uncaught-exception handler. Each
  domain keeps its specific record; this one is where "what's gone
  wrong across the whole app" lives.
- **Plugin Validation's "Dependencies" check reads a field
  `manifest.py` doesn't formally validate.** `depends_on: [plugin_id,
  ...]` is a convention `validate_plugins` understands (checks each
  listed id is installed and enabled) so the spec's own "Dependencies"
  criterion has something concrete to check — but `manifest.validate_manifest`
  was deliberately left alone rather than extending Part 15's schema
  after the fact; a manifest without `depends_on` is unaffected either
  way, and a real dependency-resolution system (install order,
  version-range constraints) is more than this pass attempted.
- **A real bug this part's own build caught, twice.** Two separate
  `str_replace` calls against `plugins/service.py` failed because the
  in-progress edit's `old_str` no longer matched the file's actual
  current text — both were re-attempted after re-reading the file, not
  worked around by guessing. Left in this note because it's a real
  example of the general rule the whole build follows: a failed edit
  means re-read and retry against ground truth, never patch around the
  mismatch.
- **Icon casing bugs are the recurring class of frontend mistake this
  part hit.** `EmptyState`'s `icon={Blocks}` pattern (component
  reference, not `<Blocks />`) was already correct from Part 15's own
  fix, but two new icon names in `DiagnosticsView`/`Sidebar` were
  wrong on first pass — `Lifebuoy` (doesn't exist) instead of
  `LifeBuoy`, caught immediately by grepping lucide-react's actual
  export list rather than guessing at casing a second time.

## Part 17: what shipped, and the deliberate lines it drew

Version History, Migration Preview, Automatic Backup + Migration
Report, an honest answer on Rollback, Plugin API Versioning, Export
Format Versioning, a real (if currently empty) Deprecation Policy, and
Future Media Types all shipped as real, tested code — mostly by
composing what Parts 1–16 already built rather than adding new
machinery. A few deliberate, documented lines:

- **Two migration flows exist on purpose, not by accident.**
  `db/connection.py::ensure_library` still applies pending migrations
  silently on every normal launch — exactly like it always has, and
  exactly like every other real desktop app's own auto-migrate-on-open
  behavior, since requiring manual confirmation just to open the app
  would be its own bad UX. `migration.run_migration_with_backup` is
  the *other* one: an explicit flow for someone who wants to see
  what's pending, get a safety backup first, and read a real report
  afterward. Both call the same underlying `db/migrator.py` functions;
  neither is a workaround for the other.
- **A real, if minor, bug this part's own build caught: a stale
  docstring caught by actually reading the code it described.**
  `db/migrator.py`'s docstring claimed `ensure_library` already logged
  applied migrations to the `history` table — it didn't (the call was
  never wired), and `history` turns out to be the wrong table anyway
  (`history.media_id` is scoped to one media item; an app-level event
  like "a migration ran" has no natural value for it). Fixed by
  actually wiring the log call — to Part 16's `logs` table, the
  correct home — rather than just correcting the docstring to match
  the (wrong) status quo.
- **`DORWY_VERSION` moved to its own module.** It used to live in
  `diagnostics/service.py` (Part 16); `portability/service.py` needed
  it too for Export Format Versioning, but `diagnostics/service.py`
  already imports `portability/service.py` (for Simulation Mode), so
  importing the other way would have been a circular import. A
  one-constant `version.py` both modules import from was the fix —
  worth naming because it's a small, real example of a dependency
  direction actually mattering, not just a style preference.
- **Rollback is answered honestly, not padded out.** Every migration
  in this codebase is additive (`CREATE TABLE IF NOT EXISTS`, `ALTER
  TABLE ... ADD COLUMN` — never a `DROP`), which is exactly what makes
  running them silently on every launch safe. It also means there's no
  generated undo script that could reverse one without risking data a
  newer column or table might already hold. `explain_rollback` says
  exactly that and points at restoring the pre-migration backup
  (Part 17's own suggested fallback) — not a fabricated rollback
  feature.
- **The Deprecation Policy mechanism is real; the registry is
  empty.** `DEPRECATED_SETTINGS` has nothing in it because this is a
  first release — nothing has been deprecated yet. Rather than skip
  the feature for lack of a real example, the mechanism itself is
  built and tested (a hypothetical entry, added and removed within one
  test, proves `list_deprecated_settings_in_use` actually surfaces
  what's registered) — a future removal is one dict entry, not a
  redesign.
- **Plugin API Versioning is optional and warns, never blocks.**
  `min_dorwy_version`/`max_dorwy_version` are manifest keys this build
  recognizes but never requires — `plugins.manifest.validate_manifest`
  was deliberately left alone rather than retrofitting Part 15's
  schema, so a manifest omitting them is simply not checked (Part 17's
  own LEGACY SUPPORT: "gracefully handle unknown fields"), and a
  manifest declaring an incompatible range gets a warning list back
  from `check_plugin_compatibility`, never a hard failure — the spec
  says "warn users," not "block installation."
- **A test bug caught before it became a false confidence: a fake
  "old database" that wasn't actually old.** An early version of
  `test_migration.py` simulated "a database from before some
  migrations existed" by deleting rows from `schema_migrations` while
  leaving the real schema fully current — which meant "applying" the
  fake-pending migrations tried to re-run `ALTER TABLE ADD COLUMN` on
  a column that already existed, failing with a real SQLite error the
  test wasn't expecting. Fixed by building a genuinely partial
  database instead (copying only the first N real migration files
  into a scratch directory and applying just those), so the test
  proves what it claims to prove rather than passing by coincidence.

`metadata/service.py`'s confidence/ownership system remains
deliberately shaped so a future online metadata source (Part 6:
"FUTURE ONLINE METADATA" — explicitly optional, never required) is
just another `owner` value, not a redesign — the same forward
compatibility Part 17 itself asks for.

Migrating data *from* other media managers used to be listed here as
entirely unattempted, and a UI for choosing which specific
media/collections go into a portability export used to be listed as a
backend-only gap. Both are now real: `importers/letterboxd.py`
handles the first, concretely, for the one tool a general "from
anywhere" pass could never have covered (see this file's Part 17
table entry and README.md for why Letterboxd specifically); the
export scope picker exists in `PluginsView`'s Import & Export tab
(`ExportSection`'s `everything`/`selected` mode, choosing specific
media and/or collections before building the package).

## Decisions the spec left open

- **Media hierarchy**: one `media` table for every type (movie,
  series, season, episode, album, song, course, lesson, ...),
  related to itself via `parent_media_id` + `sort_order`. Matches
  "every media type simply extends the base information" (Part 3)
  literally, and means a new media type is a new `media_type` string,
  never a new table.
- **Type-specific fields**: deferred. Runtime/language/etc. cover the
  common cases; something genre-specific (episode "air date" vs. a
  course lesson's "duration_minutes") will want either a JSON column
  or a per-type extension table once real metadata import (Part 6)
  needs it. Didn't want to guess the shape of a table nobody reads
  from yet.
- **`current_rating` on `media`**: a cached snapshot of the latest
  `overall` score, kept only so the library grid can sort/filter by
  rating without joining the full `ratings` history on every page
  load. The history itself is never overwritten, per Part 3.
- **App icon**: generated from `logo-light.png` (the app needs one
  fixed icon across OSes; the dark variant is used inside the app's
  own dark theme instead). Regenerate the full platform set —
  `.icns`, `.ico`, every resolution — with `npm run tauri icon
  branding/logo/logo-light.png` once Tauri CLI is installed; this repo
  ships only the PNG sizes that don't need that tool.
- **Timeline population**: rather than reconstructing a media item's
  timeline by querying notes/ratings/bookmarks separately at render
  time, each of those services writes one row to `timeline_events`
  when it does its own insert (see `timeline/service.py`'s
  `record_event`, called from `notes`, `ratings`, and `bookmarks`).
  One append-only feed, one query, always in order — and the cost is
  paid once, at write time, not on every page view.
- **Continue marker**: `bookmarks.is_continue_marker` is deliberately
  exclusive per media item — setting a new one clears any previous
  one for that same media (`add_bookmark`'s implementation). Nothing
  in the spec forces this, but an ambiguous "continue" shelf would be
  worse than a single clear one.
- **Packaging the Python runtime**: `python_bridge.rs` currently shells
  out to whatever `python3` is on the developer's PATH. That's fine
  for running from source. A distributable installer should bundle a
  Python runtime (e.g. via `pyoxidizer` or a `python-build-standalone`
  binary as a Tauri sidecar) so end users never need Python installed
  — noted here rather than guessed at, since it's a packaging decision
  best made close to a release, not during initial scaffolding.
- **`branding/` vs. `assets/`**: Part 2 names `assets/` as the runtime
  folder for imported artwork (`covers/`, `backdrops/`, `gallery/`,
  `artists/`, `albums/`, `screenshots/`, `avatars/` — all per-user data,
  gitignored). The two logo files supplied for this project are shipped,
  source-controlled brand assets, not user data, so they live in
  `branding/logo/` instead — freeing `assets/` to mean exactly what Part
  2 says it means, with no naming collision.
- **Scanner transactions are per-file, not per-scan**: an earlier
  version of `scan_folder` wrapped the entire directory walk in one
  transaction, which meant a crash partway through a large import would
  roll back *everything*, including files that were already safely on
  disk. Part 6's RECOVERY section calls for interrupted imports to
  "resume safely" — that only works if each file's rows commit on their
  own, so a rescan after a crash sees exactly the files it already
  processed as `skipped_existing` and picks up cleanly from there.
- **Filename guessing stays deliberately narrow**: `metadata/filename_parser.py`
  only pulls a release year and a season/episode marker — both reliable,
  purely offline signals. It doesn't attempt release-group stripping,
  resolution/codec removal, or multi-language title detection; those
  need either a much larger heuristic surface or an actual metadata
  source to be trustworthy, and a wrong guess with unearned confidence
  is worse than an honest "missing". Every guess it does make is
  recorded through `metadata.service` as `confidence='guessed'`,
  never anything stronger.
- **Artwork is copied in, source media files are only referenced**: this
  is a deliberate asymmetry, not an inconsistency. A source video/audio
  file is the user's own — Dorwy only ever stores a path to it (Part 2:
  MEDIA STORAGE). An image the user picks *as artwork* becomes Dorwy's
  own data the moment it's added (Part 6: CUSTOM ARTWORK), so
  `artwork/service.py` copies it into the library's `assets/` folder.
  The original stays wherever the user found it either way.
- **Quiet Mode lives in `settings`, not a new table**: it's one JSON
  document (`{"enabled": bool, "schedule": [...]}`), which is exactly
  what the existing key/value `settings` table is for — a dedicated
  `quiet_mode` table would hold exactly one row, forever.
- **"Major rating change" is a fixed threshold, not a setting**: a
  swing of 2.0 or more on the 0–10 `overall` scale triggers an
  automatic snapshot (`cli.py::MAJOR_RATING_CHANGE_THRESHOLD`). The
  spec names "Major Rating Change" as a trigger without defining
  "major"; 2.0 was picked as a value large enough that it won't fire
  on every re-rating, not derived from anything in the spec. Making it
  user-configurable is a natural follow-up once there's a settings UI
  section for it.
- **Where the major-rating-change check lives**: in `cli.py`, not
  inside `ratings/service.py`. `snapshots/service.py` already imports
  `ratings.service` (to read the rating a snapshot is capturing), so
  the reverse import would be circular. `cli.py` sits above both, the
  same place the artwork commands' path-derivation logic already
  lives, so this follows an existing pattern rather than inventing a
  new layer.
- **Notifications are never suppressed, only quiet**: Quiet Mode
  controls whether the UI would show a transient toast for a given
  notification — nothing here builds that toast yet, `NotificationCenter`
  is a pull-model bell the user opens, not a push popup. The
  notification row itself is always written regardless of Quiet Mode,
  in keeping with Part 8's own append-only philosophy for history:
  nothing about *what happened* should depend on what time it happened.
- **Anniversaries are computed on demand, not pushed**: see "What's out
  of scope" above — `list_anniversaries` runs a plain date-range query
  over `history` every time `HomeView` loads, rather than being
  precomputed or scheduled.
- **Automation rules are data, never code**: a rule's conditions and
  actions are stored as plain JSON in `automation_rules` and
  interpreted by `automation/service.py` — never `eval`'d or otherwise
  executed as code. This is a deliberate security boundary as much as
  a design choice: importing a rule someone else exported (`import_rule`)
  can never do more than the same fixed set of actions the UI itself
  offers.
- **Automation depth is capped, not just "no self-trigger"**: Part 9
  asks for "prevent recursive rules" and "prevent infinite loops."
  `MAX_AUTOMATION_DEPTH` (3) caps how many event-triggered hops one
  original event can cause, and `visited_rule_ids` stops a rule from
  re-triggering itself within one dispatch chain — together they catch
  both direct self-recursion (A triggers A) and longer cycles (A
  triggers B triggers A) rather than only the direct case.
- **Where `dispatch_event` is called from**: `cli.py`'s command
  wrappers, right after the real action happens — never from inside
  the low-level service functions themselves (`notes/service.py`,
  `bookmarks/service.py`, etc.). Automation already imports from those
  services to *run its actions* (adding a tag, creating a note, ...);
  having them import automation back to *fire events* would be a
  circular import. `cli.py` sits above every service module, so it's
  the one place that can safely call both directions.
