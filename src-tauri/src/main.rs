// GUI subsystem on Windows release builds: no console window is
// allocated for the app at all. Debug builds keep the default console
// subsystem so backend errors are visible while developing.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod commands;
mod python_bridge;
mod startup_behavior;
mod startup_settings;
mod tray;

use commands::AppPaths;
use tauri::Manager;

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            let app_paths = AppPaths::resolve(&app.handle());

            let db_dir = app_paths
                .db_path
                .lock()
                .expect("db path lock poisoned during setup")
                .parent()
                .expect("db path has no parent directory")
                .to_path_buf();
            std::fs::create_dir_all(&db_dir).expect("failed to create library data directory");

            app.manage(app_paths);

            // Window behavior settings (run at start / start in tray /
            // close to tray) live in the library's settings table, read
            // directly here before the main window shows — the webview
            // isn't up yet, so the frontend can't apply these itself.
            // On a first launch the table doesn't exist yet; defaults
            // (show window, normal close) apply until the user picks
            // something in Settings → General.
            let settings = startup_settings::read_window_settings(
                &app.state::<AppPaths>().backend_dir,
                app.state::<AppPaths>()
                    .db_path
                    .lock()
                    .expect("db path lock poisoned during startup settings read")
                    .to_str()
                    .unwrap_or_default(),
            );
            if let Some(window) = app.get_webview_window("main") {
                let launched_to_tray = std::env::args().any(|arg| arg == "--dorwy-tray");
                if settings.start_in_tray || launched_to_tray {
                    let _ = window.hide();
                }
            }
            app.manage(std::sync::Mutex::new(settings));

            // Reconcile the HKCU Run key on every launch. The Run key
            // is the only startup artifact the OS itself consults, so
            // re-deriving it here keeps registry and settings honest:
            // if a previous attempt failed (or the entry was removed
            // out-of-band), the next launch heals it instead of
            // silently staying unregistered. Failures are non-fatal —
            // the Settings UI surfaces registry errors when the user
            // actually toggles the checkboxes.
            if let Ok(current_exe) = std::env::current_exe() {
                if let Err(err) = startup_behavior::apply_autostart_flags(
                    &current_exe.to_string_lossy(),
                    settings.run_at_start,
                    settings.start_in_tray,
                ) {
                    eprintln!("[startup] autostart reconciliation failed: {err}");
                }
            }

            // Tray icon with Show/Quit — always present, so "close to
            // tray" always has somewhere to go back from.
            tray::create_tray(app.handle().clone());

            // Part 9: SCHEDULED AUTOMATION. A plain polling thread, not a
            // new async-runtime dependency (see Cargo.toml's "small
            // dependency set" note) — scheduled rules only need
            // coarse-grained checking (automation/service.py's due-checking
            // is interval-based, not to-the-second), and this only runs
            // while the app is open. A rule missed because the app was
            // closed simply runs the next time it's open and due, per
            // is_schedule_due's "has enough time elapsed" check rather
            // than trying to catch up on every missed occurrence.
            let scheduler_handle = app.handle().clone();
            std::thread::spawn(move || loop {
                std::thread::sleep(std::time::Duration::from_secs(15 * 60));
                if let Some(app_paths) = scheduler_handle.try_state::<AppPaths>() {
                    if let Err(err) = commands::run_due_scheduled_rules(app_paths.clone()) {
                        eprintln!("[automation] scheduled rule check failed: {err}");
                    }
                    // Part 8: DAILY DIGEST. Same thread, same tick — force
                    // stays false here, so notifications/digest.py's own
                    // once-a-day gate (not this 15-minute interval) is
                    // what decides whether this actually does anything.
                    if let Err(err) = commands::run_daily_digest(app_paths.clone(), None) {
                        eprintln!("[notifications] daily digest check failed: {err}");
                    }
                    if let Ok(cfg) = commands::get_watch_config(app_paths.clone()) {
                        if cfg.get("enabled").and_then(|v| v.as_bool()) == Some(true) {
                            if let Err(err) = commands::sync_watched_folders(app_paths) {
                                eprintln!("[watcher] folder sync failed: {err}");
                            }
                        }
                    }
                }
            });

            Ok(())
        })
        .on_window_event(|window, event| {
            // Close-to-tray: with the setting enabled, hide the main
            // window instead of closing it — the always-present tray
            // icon (tray.rs) is the way back, and its Quit item is
            // the only way to exit for real.
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                let close_to_tray = window
                    .app_handle()
                    .try_state::<std::sync::Mutex<startup_settings::WindowSettings>>()
                    .and_then(|s| s.lock().ok().map(|g| g.close_to_tray))
                    .unwrap_or(false);
                if close_to_tray {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            commands::init_library,
            commands::scan_folder,
            commands::list_media,
            commands::count_media,
            commands::list_imported_roots,
            commands::preview_remove_imported_root,
            commands::remove_imported_root,
            commands::removed_root_info,
            commands::list_removed_roots,
            commands::bulk_restore_media,
            commands::get_window_settings,
            commands::set_window_setting,
            commands::get_media,
            commands::get_media_files,
            commands::open_file_in_default_app,
            commands::toggle_favorite,
            commands::toggle_pinned,
            commands::set_favorite,
            commands::set_pinned,
            commands::set_archived,
            commands::set_hidden,
            commands::set_completed,
            commands::add_note,
            commands::list_notes,
            commands::edit_note,
            commands::get_note_revisions,
            commands::restore_note_revision,
            commands::toggle_note_pinned,
            commands::toggle_note_favorite,
            commands::add_rating,
            commands::get_rating_history,
            commands::search_library,
            commands::count_search,
            commands::get_setting,
            commands::set_setting,
            commands::create_collection,
            commands::list_collections,
            commands::add_media_to_collection,
            commands::remove_media_from_collection,
            commands::list_collection_media,
            commands::count_collection_media,
            commands::list_collections_for_media,
            commands::tag_media,
            commands::untag_media,
            commands::list_tags_for_media,
            commands::list_all_tags,
            commands::list_media_by_tag,
            commands::count_media_by_tag,
            commands::add_bookmark,
            commands::list_bookmarks,
            commands::touch_bookmark,
            commands::list_continue_bookmarks,
            commands::list_all_bookmarks,
            commands::list_timeline,
            commands::add_person,
            commands::remove_person,
            commands::list_people_for_media,
            commands::list_media_by_person,
            commands::add_genre,
            commands::remove_genre,
            commands::list_genres_for_media,
            commands::list_media_by_genre,
            commands::record_watch_session,
            commands::get_watch_history,
            commands::list_recently_watched,
            commands::list_recent_history,
            commands::list_history_for_media,
            commands::add_attachment,
            commands::list_attachments,
            commands::remove_attachment,
            commands::add_lyrics,
            commands::get_latest_lyrics,
            commands::create_franchise,
            commands::list_franchises,
            commands::set_media_franchise,
            commands::list_media_by_franchise,
            commands::get_library_stats,
            commands::all_settings,
            commands::get_collection,
            commands::get_franchise,
            commands::get_latest_rating,
            commands::list_lyrics,
            commands::get_field_states,
            commands::set_field_from_user,
            commands::lock_field,
            commands::unlock_field,
            commands::get_field_history,
            commands::find_possible_duplicates,
            commands::verify_media_files,
            commands::list_missing_media,
            commands::list_import_runs,
            commands::add_artwork,
            commands::list_artwork,
            commands::set_favorite_artwork,
            commands::remove_artwork,
            commands::add_gallery_image,
            commands::list_gallery,
            commands::remove_gallery_image,
            commands::toggle_gallery_favorite,
            commands::generate_thumbnail,
            commands::generate_thumbnails_batch,
            commands::add_journal_entry,
            commands::get_journal_entry,
            commands::list_journal_entries,
            commands::edit_journal_entry,
            commands::get_journal_entry_revisions,
            commands::tag_journal_entry,
            commands::list_tags_for_journal_entry,
            commands::add_quote,
            commands::get_quote,
            commands::list_quotes,
            commands::edit_quote,
            commands::get_quote_revisions,
            commands::toggle_quote_favorite,
            commands::add_favorite_scene,
            commands::get_favorite_scene,
            commands::list_favorite_scenes,
            commands::remove_favorite_scene,
            commands::export_media_knowledge,
            commands::export_media_knowledge_to_file,
            commands::create_snapshot,
            commands::get_snapshot,
            commands::list_snapshots,
            commands::compare_snapshots,
            commands::list_notifications,
            commands::count_unread_notifications,
            commands::mark_notification_read,
            commands::mark_all_notifications_read,
            commands::get_notification_preferences,
            commands::set_notification_preference,
            commands::get_quiet_mode,
            commands::set_quiet_mode,
            commands::list_anniversaries,
            commands::list_journal_memories,
            commands::run_daily_digest,
            commands::create_automation_rule,
            commands::get_automation_rule,
            commands::list_automation_rules,
            commands::update_automation_rule,
            commands::enable_automation_rule,
            commands::disable_automation_rule,
            commands::delete_automation_rule,
            commands::duplicate_automation_rule,
            commands::export_automation_rule,
            commands::import_automation_rule,
            commands::test_automation_rule,
            commands::list_automation_rule_runs,
            commands::clear_automation_rule_runs,
            commands::run_due_scheduled_rules,
            commands::add_command_alias,
            commands::remove_command_alias,
            commands::list_command_aliases,
            commands::resolve_command_alias,
            commands::favorite_command,
            commands::unfavorite_command,
            commands::list_favorite_commands,
            commands::record_command_execution,
            commands::list_recent_commands,
            commands::list_frequent_commands,
            commands::record_recent_item,
            commands::list_recent_items,
            commands::get_shortcuts,
            commands::set_shortcut,
            commands::reset_shortcut,
            commands::reset_all_shortcuts,
            commands::detect_shortcut_conflicts,
            commands::export_shortcuts,
            commands::import_shortcuts,
            commands::create_workspace,
            commands::get_workspace,
            commands::list_workspaces,
            commands::rename_workspace,
            commands::update_workspace,
            commands::delete_workspace,
            commands::switch_workspace,
            commands::bulk_add_tag,
            commands::bulk_remove_tag,
            commands::bulk_set_favorite,
            commands::bulk_set_pinned,
            commands::bulk_set_archived,
            commands::bulk_add_to_collection,
            commands::bulk_create_snapshot,
            commands::bulk_verify_metadata,
            commands::undo,
            commands::redo,
            commands::get_undo_state,
            commands::get_or_create_uuid,
            commands::resolve_uuid,
            commands::add_alias,
            commands::remove_alias,
            commands::list_aliases,
            commands::resolve_link,
            commands::add_relationship,
            commands::remove_relationship,
            commands::list_relationships,
            commands::list_backlinks,
            commands::validate_references,
            commands::repair_broken_references,
            commands::rename_media,
            commands::trash_media,
            commands::restore_media,
            commands::list_trash,
            commands::purge_trashed_media,
            commands::purge_all_trashed_media,
            commands::merge_tags,
            commands::merge_collections,
            commands::merge_people,
            commands::get_media_profile,
            commands::get_rating_trend,
            commands::get_personal_importance_score,
            commands::set_personal_importance_enabled,
            commands::get_activity_timeline,
            commands::get_learning_insights,
            commands::get_music_insights,
            commands::get_movie_insights,
            commands::get_library_insights,
            commands::get_collection_insights,
            commands::get_tag_insights,
            commands::export_insights_report,
            commands::export_insights_report_to_file,
            commands::create_job,
            commands::get_job,
            commands::list_jobs,
            commands::run_job,
            commands::pause_job,
            commands::resume_job,
            commands::cancel_job,
            commands::retry_job,
            commands::duplicate_job,
            commands::set_job_priority,
            commands::delete_job,
            commands::clear_finished_jobs,
            commands::list_job_logs,
            commands::export_job_log,
            commands::delete_job_log,
            commands::get_resource_usage,
            commands::get_resource_limits,
            commands::set_resource_limit,
            commands::get_cache_breakdown,
            commands::clear_cache,
            commands::run_integrity_check,
            commands::optimize_database,
            commands::vacuum_database,
            commands::create_backup,
            commands::list_backups,
            commands::restore_backup,
            commands::run_health_check,
            commands::get_health_score,
            commands::list_health_history,
            commands::get_health_history_entry,
            commands::log_health_repair,
            commands::get_maintenance_profile,
            commands::set_maintenance_profile,
            commands::set_health_check_schedule,
            commands::validate_backup,
            commands::export_health_report,
            commands::install_plugin,
            commands::get_plugin,
            commands::list_plugins,
            commands::enable_plugin,
            commands::disable_plugin,
            commands::update_plugin,
            commands::reload_plugin,
            commands::remove_plugin,
            commands::grant_plugin_permission,
            commands::revoke_plugin_permission,
            commands::list_plugin_permissions,
            commands::set_plugin_data,
            commands::get_plugin_data,
            commands::list_plugin_data,
            commands::register_plugin_capability,
            commands::unregister_plugin_capability,
            commands::list_plugin_capabilities,
            commands::list_plugin_commands,
            commands::run_plugin_command,
            commands::subscribe_plugin_event,
            commands::unsubscribe_plugin_event,
            commands::list_plugin_event_subscriptions,
            commands::list_plugin_event_log,
            commands::log_plugin_error,
            commands::list_plugin_errors,
            commands::clear_plugin_errors,
            commands::build_export_package,
            commands::export_package_to_file,
            commands::preview_import,
            commands::import_package,
            commands::list_portability_import_runs,
            commands::preview_letterboxd_import,
            commands::import_letterboxd,
            commands::export_archive,
            commands::list_logs,
            commands::list_log_components,
            commands::clear_logs,
            commands::export_logs,
            commands::get_safe_mode_status,
            commands::enable_safe_mode,
            commands::disable_safe_mode,
            commands::reset_configuration,
            commands::reset_theme,
            commands::validate_database,
            commands::validate_search_index,
            commands::validate_plugins,
            commands::validate_themes,
            commands::validate_workspaces,
            commands::validate_automation,
            commands::validate_health,
            commands::run_diagnostics,
            commands::simulate_export,
            commands::simulate_import,
            commands::simulate_automation_rule,
            commands::preview_repair_broken_references,
            commands::benchmark_search,
            commands::benchmark_database,
            commands::benchmark_thumbnail,
            commands::benchmark_metadata,
            commands::run_benchmarks,
            commands::generate_diagnostic_snapshot,
            commands::export_diagnostic_snapshot,
            commands::list_recovery_history,
            commands::run_repair,
            commands::get_version_info,
            commands::list_migration_history,
            commands::preview_migration,
            commands::run_migration_with_backup,
            commands::list_migration_reports,
            commands::explain_rollback,
            commands::check_plugin_compatibility,
            commands::list_deprecated_settings_in_use,
            commands::list_known_media_types,
            commands::semantic_search,
            commands::find_related_media,
            commands::get_watch_config,
            commands::set_watch_config,
            commands::sync_watched_folders,
            commands::enrich_media_metadata,
            commands::export_encrypted_snapshot,
            commands::list_encrypted_snapshots,
            commands::restore_encrypted_snapshot,
            commands::get_home_snapshot,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
