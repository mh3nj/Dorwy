//! Tauri commands exposed to the frontend via `@tauri-apps/api`'s `invoke()`.
//!
//! Each command is a thin wrapper: build a JSON `args` object, hand it
//! to the Python backend through [`crate::python_bridge::call_python`],
//! and return whatever comes back. Business logic and validation live
//! in Python (`backend/dorwy/*/service.py`) — see Part 2's modular
//! architecture principle: "Every module should expose a clean
//! interface."

use crate::python_bridge::call_python;
use serde_json::{json, Value};
use std::path::PathBuf;
use std::sync::Mutex;
use tauri::{AppHandle, Manager, State};

/// Paths resolved once at startup and shared across every command call.
pub struct AppPaths {
    pub backend_dir: PathBuf,
    pub db_path: Mutex<PathBuf>,
}

impl AppPaths {
    pub fn resolve(app: &AppHandle) -> Self {
        // Development layout: src-tauri/ and backend/ live side by side.
        // A packaged build instead finds the backend (and the bundled
        // Python runtime) under Tauri's resource directory — see the
        // `resources` map in tauri.conf.json.
        let backend_dir = if cfg!(debug_assertions) {
            PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../backend")
        } else {
            app.path()
                .resolve("backend", tauri::path::BaseDirectory::Resource)
                .expect("failed to resolve the bundled backend resource directory")
        };

        // The Python bridge resolves the bundled interpreter relative to
        // the same resource directory (it has no app handle of its own).
        if !cfg!(debug_assertions) {
            if let Ok(resource_dir) = app.path().resource_dir() {
                std::env::set_var("DORWY_RESOURCE_DIR", &resource_dir);
            }
        }

        let app_data_dir = app
            .path()
            .app_data_dir()
            .expect("failed to resolve app data dir");

        // MVP: a single default library. Part 4/5's multi-library
        // support (each with its own SQLite file) is a natural next
        // step on top of this same AppPaths struct.
        let db_path = app_data_dir
            .join("libraries")
            .join("default")
            .join("library.db");

        Self {
            backend_dir,
            db_path: Mutex::new(db_path),
        }
    }
}

fn run(app_paths: &AppPaths, command: &str, args: Value) -> Result<Value, String> {
    let db_path = app_paths
        .db_path
        .lock()
        .map_err(|_| "internal error: db path lock poisoned".to_string())?
        .to_string_lossy()
        .to_string();
    call_python(&app_paths.backend_dir, command, args, &db_path)
}

#[tauri::command]
pub fn init_library(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "init_library", json!({}))
}

#[tauri::command]
pub fn scan_folder(
    state: State<AppPaths>,
    root_path: String,
    media_type: String,
) -> Result<Value, String> {
    run(
        &state,
        "scan_folder",
        json!({ "root_path": root_path, "media_type": media_type }),
    )
}

#[tauri::command]
pub fn list_media(
    state: State<AppPaths>,
    media_type: Option<String>,
    favorite_only: Option<bool>,
    pinned_only: Option<bool>,
    order_by: Option<String>,
    limit: Option<i64>,
    offset: Option<i64>,
    min_rating: Option<f64>,
    max_rating: Option<f64>,
) -> Result<Value, String> {
    run(
        &state,
        "list_media",
        json!({
            "media_type": media_type,
            "favorite_only": favorite_only.unwrap_or(false),
            "pinned_only": pinned_only.unwrap_or(false),
            "order_by": order_by.unwrap_or_else(|| "sort_title".to_string()),
            "limit": limit.unwrap_or(50),
            "offset": offset.unwrap_or(0),
            "min_rating": min_rating,
            "max_rating": max_rating,
        }),
    )
}

/// Total row count behind the same filters list_media applies — the
/// paged grid header's "x of y items" and the pagination controls'
/// last-page number come from here.
#[tauri::command]
pub fn count_media(
    state: State<AppPaths>,
    media_type: Option<String>,
    favorite_only: Option<bool>,
    pinned_only: Option<bool>,
    min_rating: Option<f64>,
    max_rating: Option<f64>,
) -> Result<Value, String> {
    run(
        &state,
        "count_media",
        json!({
            "media_type": media_type,
            "favorite_only": favorite_only.unwrap_or(false),
            "pinned_only": pinned_only.unwrap_or(false),
            "min_rating": min_rating,
            "max_rating": max_rating,
        }),
    )
}

#[tauri::command]
pub fn get_media(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_media", json!({ "media_id": media_id }))
}

/// Playback hand-off: every file registered for one media item (the
/// paths live in the `media_files` table, not on the media row itself).
#[tauri::command]
pub fn get_media_files(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_media_files", json!({ "media_id": media_id }))
}

/// Playback hand-off: open one of the item's files with whatever app the
/// operating system associates with it (Part 2: playback stays with the
/// user's own player). The Python side raises when the item has no file
/// or the file is gone, so the UI can show a real message.
#[tauri::command]
pub fn open_file_in_default_app(
    state: State<AppPaths>,
    media_id: i64,
    file_id: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "open_file_in_default_app",
        json!({ "media_id": media_id, "file_id": file_id }),
    )
}

#[tauri::command]
pub fn toggle_favorite(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "toggle_favorite", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn toggle_pinned(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "toggle_pinned", json!({ "media_id": media_id }))
}

// Idempotent counterparts to the two toggles above — same reasoning as
// the Python service layer (dorwy/library/service.py): automation
// rules (Part 9) need a setter that can never flip a value back and
// forth when the same rule runs twice, and a checkbox-style control in
// the UI is sometimes more natural than a toggle.
#[tauri::command]
pub fn set_favorite(state: State<AppPaths>, media_id: i64, value: bool) -> Result<Value, String> {
    run(
        &state,
        "set_favorite",
        json!({ "media_id": media_id, "value": value }),
    )
}

#[tauri::command]
pub fn set_pinned(state: State<AppPaths>, media_id: i64, value: bool) -> Result<Value, String> {
    run(
        &state,
        "set_pinned",
        json!({ "media_id": media_id, "value": value }),
    )
}

#[tauri::command]
pub fn set_archived(state: State<AppPaths>, media_id: i64, value: bool) -> Result<Value, String> {
    run(
        &state,
        "set_archived",
        json!({ "media_id": media_id, "value": value }),
    )
}

#[tauri::command]
pub fn set_hidden(state: State<AppPaths>, media_id: i64, value: bool) -> Result<Value, String> {
    run(
        &state,
        "set_hidden",
        json!({ "media_id": media_id, "value": value }),
    )
}

#[tauri::command]
pub fn set_completed(
    state: State<AppPaths>,
    media_id: i64,
    completed: bool,
) -> Result<Value, String> {
    run(
        &state,
        "set_completed",
        json!({ "media_id": media_id, "completed": completed }),
    )
}

#[tauri::command]
pub fn add_note(
    state: State<AppPaths>,
    media_id: i64,
    markdown_content: String,
    parent_note_id: Option<i64>,
    timestamp_seconds: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "add_note",
        json!({
            "media_id": media_id,
            "markdown_content": markdown_content,
            "parent_note_id": parent_note_id,
            "timestamp_seconds": timestamp_seconds,
        }),
    )
}

#[tauri::command]
pub fn list_notes(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_notes", json!({ "media_id": media_id }))
}

/// Part 7: EDIT HISTORY — the previous text is archived automatically;
/// this just supplies the new text.
#[tauri::command]
pub fn edit_note(state: State<AppPaths>, note_id: i64, markdown_content: String) -> Result<Value, String> {
    run(&state, "edit_note", json!({ "note_id": note_id, "markdown_content": markdown_content }))
}

#[tauri::command]
pub fn get_note_revisions(state: State<AppPaths>, note_id: i64) -> Result<Value, String> {
    run(&state, "get_note_revisions", json!({ "note_id": note_id }))
}

#[tauri::command]
pub fn restore_note_revision(state: State<AppPaths>, note_id: i64, revision_id: i64) -> Result<Value, String> {
    run(&state, "restore_note_revision", json!({ "note_id": note_id, "revision_id": revision_id }))
}

/// Part 7: PINNED NOTES — "temporary importance", always sorts first.
#[tauri::command]
pub fn toggle_note_pinned(state: State<AppPaths>, note_id: i64) -> Result<Value, String> {
    run(&state, "toggle_note_pinned", json!({ "note_id": note_id }))
}

/// Part 7: FAVORITE NOTES — "permanent importance", a separate toggle
/// from Pinned on purpose.
#[tauri::command]
pub fn toggle_note_favorite(state: State<AppPaths>, note_id: i64) -> Result<Value, String> {
    run(&state, "toggle_note_favorite", json!({ "note_id": note_id }))
}

#[tauri::command]
pub fn add_rating(
    state: State<AppPaths>,
    media_id: i64,
    overall: f64,
    comment: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "add_rating",
        json!({ "media_id": media_id, "overall": overall, "comment": comment }),
    )
}

#[tauri::command]
pub fn get_rating_history(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_rating_history", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn search_library(
    state: State<AppPaths>,
    query: String,
    limit: Option<i64>,
    offset: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "search",
        json!({
            "query": query,
            "limit": limit.unwrap_or(25),
            "offset": offset.unwrap_or(0),
        }),
    )
}

/// How many rows a search *would* return — the live search dropdown
/// shows "showing x of y" when more matches exist past the page.
#[tauri::command]
pub fn count_search(state: State<AppPaths>, query: String) -> Result<Value, String> {
    run(&state, "count_search", json!({ "query": query }))
}

#[tauri::command]
pub fn get_setting(state: State<AppPaths>, key: String) -> Result<Value, String> {
    run(&state, "get_setting", json!({ "key": key }))
}

#[tauri::command]
pub fn set_setting(state: State<AppPaths>, key: String, value: String) -> Result<Value, String> {
    run(&state, "set_setting", json!({ "key": key, "value": value }))
}

/// Settings → General: the three window-behavior checkboxes
/// (run at startup / run at startup in tray / close to tray).
///
/// The two autostart flags are mutually exclusive — the frontend
/// only ever sends one as "true", and the value stored here is
/// enforced before anything is written. Unlike plain `set_setting`,
/// this also applies the change right away: autostart updates the
/// HKCU Run key (no restart needed), close-to-tray takes effect on
/// the very next window close because the close handler reads the
/// managed WindowSettings state this updates.
fn normalize_setting_bool(value: &str) -> (&'static str, bool) {
    if value == "true" {
        ("true", true)
    } else {
        ("false", false)
    }
}

fn build_autostart_flags(key: &str, value: &str) -> Value {
    let (normalized, on) = normalize_setting_bool(value);
    let mut flags = json!({
        crate::startup_behavior::KEY_RUN_AT_START: "false",
        crate::startup_behavior::KEY_RUN_AT_START_IN_TRAY: "false",
    });
    flags[key] = json!(normalized);
    if !on {
        flags[key] = json!("false");
    }
    flags
}

fn exclusive_autostart_partner(key: &str) -> &'static str {
    if key == crate::startup_behavior::KEY_RUN_AT_START {
        crate::startup_behavior::KEY_RUN_AT_START_IN_TRAY
    } else {
        crate::startup_behavior::KEY_RUN_AT_START
    }
}

#[tauri::command]
pub fn set_window_setting(
    app: AppHandle,
    state: State<AppPaths>,
    key: String,
    value: String,
) -> Result<Value, String> {
    match key.as_str() {
        crate::startup_behavior::KEY_RUN_AT_START
        | crate::startup_behavior::KEY_RUN_AT_START_IN_TRAY => {
            let (normalized, on) = normalize_setting_bool(&value);
            let flags = build_autostart_flags(key.as_str(), normalized);
            // Mutually exclusive in SQLite too: turning one on atomically clears
            // its partner key so startup_settings cannot read conflicting flags.
            if on {
                run(
                    &state,
                    "set_setting",
                    json!({ "key": exclusive_autostart_partner(key.as_str()), "value": "false" }),
                )?;
            }
            run(&state, "set_setting", json!({ "key": key, "value": normalized }))?;
            let exe = std::env::current_exe()
                .map_err(|e| format!("failed to locate the running executable: {e}"))?;
            crate::startup_behavior::apply_autostart(&exe.to_string_lossy(), &flags)?;
            Ok(flags)
        }
        crate::startup_behavior::KEY_CLOSE_TO_TRAY => {
            let result = run(&state, "set_setting", json!({ "key": key, "value": value }));
            if result.is_ok() {
                // Update the managed state so the close-to-tray handler
                // (main.rs) sees the new value on the very next close,
                // without an app restart.
                if let Some(settings) = app.try_state::<std::sync::Mutex<crate::startup_settings::WindowSettings>>() {
                    if let Ok(mut guard) = settings.lock() {
                        guard.close_to_tray = value == "true";
                    }
                }
            }
            result
        }
        _ => Err(format!(
            "unknown window setting: {key}. Expected one of: run_at_start, run_at_start_in_tray, close_to_tray"
        )),
    }
}

// ---------------------------------------------------------------------
// Collections (Part 3 / Part 4 / Part 5: COLLECTIONS)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn create_collection(
    state: State<AppPaths>,
    name: String,
    description: Option<String>,
    parent_collection_id: Option<i64>,
    color: Option<String>,
    icon: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "create_collection",
        json!({
            "name": name,
            "description": description,
            "parent_collection_id": parent_collection_id,
            "color": color,
            "icon": icon,
        }),
    )
}

#[tauri::command]
pub fn list_collections(
    state: State<AppPaths>,
    parent_collection_id: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "list_collections",
        json!({ "parent_collection_id": parent_collection_id }),
    )
}

#[tauri::command]
pub fn add_media_to_collection(
    state: State<AppPaths>,
    media_id: i64,
    collection_id: i64,
) -> Result<Value, String> {
    run(
        &state,
        "add_media_to_collection",
        json!({ "media_id": media_id, "collection_id": collection_id }),
    )
}

#[tauri::command]
pub fn remove_media_from_collection(
    state: State<AppPaths>,
    media_id: i64,
    collection_id: i64,
) -> Result<Value, String> {
    run(
        &state,
        "remove_media_from_collection",
        json!({ "media_id": media_id, "collection_id": collection_id }),
    )
}

#[tauri::command]
pub fn list_collection_media(state: State<AppPaths>, collection_id: i64) -> Result<Value, String> {
    run(
        &state,
        "list_collection_media",
        json!({ "collection_id": collection_id }),
    )
}

/// Total items in a collection — the paged collection grid's count.
#[tauri::command]
pub fn count_collection_media(state: State<AppPaths>, collection_id: i64) -> Result<Value, String> {
    run(
        &state,
        "count_collection_media",
        json!({ "collection_id": collection_id }),
    )
}

#[tauri::command]
pub fn list_collections_for_media(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(
        &state,
        "list_collections_for_media",
        json!({ "media_id": media_id }),
    )
}

// ---------------------------------------------------------------------
// Tags (Part 3 / Part 4: TAGS)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn tag_media(state: State<AppPaths>, media_id: i64, tag_name: String) -> Result<Value, String> {
    run(
        &state,
        "tag_media",
        json!({ "media_id": media_id, "tag_name": tag_name }),
    )
}

#[tauri::command]
pub fn untag_media(state: State<AppPaths>, media_id: i64, tag_name: String) -> Result<Value, String> {
    run(
        &state,
        "untag_media",
        json!({ "media_id": media_id, "tag_name": tag_name }),
    )
}

#[tauri::command]
pub fn list_tags_for_media(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_tags_for_media", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn list_all_tags(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_all_tags", json!({}))
}

#[tauri::command]
pub fn list_media_by_tag(state: State<AppPaths>, tag_name: String) -> Result<Value, String> {
    run(&state, "list_media_by_tag", json!({ "tag_name": tag_name }))
}

/// Total items tagged `tag_name` — the paged tag grid's count.
#[tauri::command]
pub fn count_media_by_tag(state: State<AppPaths>, tag_name: String) -> Result<Value, String> {
    run(&state, "count_media_by_tag", json!({ "tag_name": tag_name }))
}

// ---------------------------------------------------------------------
// Bookmarks (Part 3 / Part 4: BOOKMARKS)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn add_bookmark(
    state: State<AppPaths>,
    media_id: i64,
    timestamp_seconds: i64,
    name: Option<String>,
    color: Option<String>,
    note: Option<String>,
    is_continue_marker: Option<bool>,
) -> Result<Value, String> {
    run(
        &state,
        "add_bookmark",
        json!({
            "media_id": media_id,
            "timestamp_seconds": timestamp_seconds,
            "name": name,
            "color": color,
            "note": note,
            "is_continue_marker": is_continue_marker.unwrap_or(false),
        }),
    )
}

#[tauri::command]
pub fn list_bookmarks(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_bookmarks", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn touch_bookmark(state: State<AppPaths>, bookmark_id: i64) -> Result<Value, String> {
    run(&state, "touch_bookmark", json!({ "bookmark_id": bookmark_id }))
}

#[tauri::command]
pub fn list_continue_bookmarks(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_continue_bookmarks", json!({}))
}

#[tauri::command]
pub fn list_all_bookmarks(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_all_bookmarks", json!({}))
}

// ---------------------------------------------------------------------
// Timeline (Part 4: TIMELINE)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn list_timeline(
    state: State<AppPaths>,
    media_id: i64,
    event_types: Option<Vec<String>>,
) -> Result<Value, String> {
    run(&state, "list_timeline", json!({ "media_id": media_id, "event_types": event_types }))
}

// ---------------------------------------------------------------------
// Relationships — people/roles and genres (Part 3: PEOPLE, GENRES)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn add_person(
    state: State<AppPaths>,
    media_id: i64,
    person_name: String,
    role: String,
    character_name: Option<String>,
    sort_order: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "add_person",
        json!({
            "media_id": media_id,
            "person_name": person_name,
            "role": role,
            "character_name": character_name,
            "sort_order": sort_order.unwrap_or(0),
        }),
    )
}

#[tauri::command]
pub fn remove_person(
    state: State<AppPaths>,
    media_id: i64,
    person_name: String,
    role: String,
) -> Result<Value, String> {
    run(
        &state,
        "remove_person",
        json!({ "media_id": media_id, "person_name": person_name, "role": role }),
    )
}

#[tauri::command]
pub fn list_people_for_media(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_people_for_media", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn list_media_by_person(state: State<AppPaths>, person_name: String) -> Result<Value, String> {
    run(&state, "list_media_by_person", json!({ "person_name": person_name }))
}

#[tauri::command]
pub fn add_genre(state: State<AppPaths>, media_id: i64, genre_name: String) -> Result<Value, String> {
    run(&state, "add_genre", json!({ "media_id": media_id, "genre_name": genre_name }))
}

#[tauri::command]
pub fn remove_genre(state: State<AppPaths>, media_id: i64, genre_name: String) -> Result<Value, String> {
    run(&state, "remove_genre", json!({ "media_id": media_id, "genre_name": genre_name }))
}

#[tauri::command]
pub fn list_genres_for_media(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_genres_for_media", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn list_media_by_genre(state: State<AppPaths>, genre_name: String) -> Result<Value, String> {
    run(&state, "list_media_by_genre", json!({ "genre_name": genre_name }))
}

// ---------------------------------------------------------------------
// Watch history (Part 3: WATCH HISTORY)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn record_watch_session(
    state: State<AppPaths>,
    media_id: i64,
    started_at: String,
    finished_at: Option<String>,
    completion_percentage: Option<f64>,
    player_used: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "record_watch_session",
        json!({
            "media_id": media_id,
            "started_at": started_at,
            "finished_at": finished_at,
            "completion_percentage": completion_percentage,
            "player_used": player_used,
        }),
    )
}

#[tauri::command]
pub fn get_watch_history(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_watch_history", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn list_recently_watched(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_recently_watched", json!({}))
}

// ---------------------------------------------------------------------
// History — read-only audit feed (Part 3: HISTORY)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn list_recent_history(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_recent_history", json!({}))
}

#[tauri::command]
pub fn list_history_for_media(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_history_for_media", json!({ "media_id": media_id }))
}

// ---------------------------------------------------------------------
// Attachments (Part 3: ATTACHMENTS)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn add_attachment(
    state: State<AppPaths>,
    media_id: i64,
    path: String,
    name: String,
    attachment_type: String,
) -> Result<Value, String> {
    run(
        &state,
        "add_attachment",
        json!({ "media_id": media_id, "path": path, "name": name, "attachment_type": attachment_type }),
    )
}

#[tauri::command]
pub fn list_attachments(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_attachments", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn remove_attachment(state: State<AppPaths>, attachment_id: i64) -> Result<Value, String> {
    run(&state, "remove_attachment", json!({ "attachment_id": attachment_id }))
}

// ---------------------------------------------------------------------
// Lyrics (Part 3: LYRICS)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn add_lyrics(
    state: State<AppPaths>,
    media_id: i64,
    content: String,
    format: Option<String>,
    language: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "add_lyrics",
        json!({
            "media_id": media_id,
            "content": content,
            "format": format.unwrap_or_else(|| "plain".to_string()),
            "language": language,
        }),
    )
}

#[tauri::command]
pub fn get_latest_lyrics(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_latest_lyrics", json!({ "media_id": media_id }))
}

// ---------------------------------------------------------------------
// Franchises (Part 3: FRANCHISES)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn create_franchise(
    state: State<AppPaths>,
    name: String,
    description: Option<String>,
) -> Result<Value, String> {
    run(&state, "create_franchise", json!({ "name": name, "description": description }))
}

#[tauri::command]
pub fn list_franchises(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_franchises", json!({}))
}

#[tauri::command]
pub fn set_media_franchise(
    state: State<AppPaths>,
    media_id: i64,
    franchise_id: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "set_media_franchise",
        json!({ "media_id": media_id, "franchise_id": franchise_id }),
    )
}

#[tauri::command]
pub fn list_media_by_franchise(state: State<AppPaths>, franchise_id: i64) -> Result<Value, String> {
    run(&state, "list_media_by_franchise", json!({ "franchise_id": franchise_id }))
}

// ---------------------------------------------------------------------
// Statistics (Part 4: STATISTICS)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn get_library_stats(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_library_stats", json!({}))
}

// ---------------------------------------------------------------------
// Settings — the one remaining unexposed read (Part 3: SETTINGS)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn all_settings(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "all_settings", json!({}))
}

// ---------------------------------------------------------------------
// A few single-item reads that had service functions and Python CLI
// commands from day one but never got a Tauri wrapper (the list views
// covered the UI's needs at the time). Added now that a "jump straight
// to one collection / one franchise / the current rating / every lyric
// version" screen is worth having.
// ---------------------------------------------------------------------

#[tauri::command]
pub fn get_collection(state: State<AppPaths>, collection_id: i64) -> Result<Value, String> {
    run(&state, "get_collection", json!({ "collection_id": collection_id }))
}

#[tauri::command]
pub fn get_franchise(state: State<AppPaths>, franchise_id: i64) -> Result<Value, String> {
    run(&state, "get_franchise", json!({ "franchise_id": franchise_id }))
}

#[tauri::command]
pub fn get_latest_rating(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_latest_rating", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn list_lyrics(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_lyrics", json!({ "media_id": media_id }))
}

// ---------------------------------------------------------------------
// Metadata Engine — field confidence, ownership & locking (Part 6:
// METADATA CONFIDENCE SYSTEM, FIELD OWNERSHIP, LOCKED FIELDS)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn get_field_states(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_field_states", json!({ "media_id": media_id }))
}

/// A manual edit from the UI. Always wins, even over a locked field —
/// see `metadata.service.set_field_from_user`'s docstring for why.
#[tauri::command]
pub fn set_field_from_user(
    state: State<AppPaths>,
    media_id: i64,
    field_name: String,
    value: Value,
    reason: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "set_field_from_user",
        json!({ "media_id": media_id, "field_name": field_name, "value": value, "reason": reason }),
    )
}

#[tauri::command]
pub fn lock_field(state: State<AppPaths>, media_id: i64, field_name: String) -> Result<Value, String> {
    run(&state, "lock_field", json!({ "media_id": media_id, "field_name": field_name }))
}

#[tauri::command]
pub fn unlock_field(state: State<AppPaths>, media_id: i64, field_name: String) -> Result<Value, String> {
    run(&state, "unlock_field", json!({ "media_id": media_id, "field_name": field_name }))
}

#[tauri::command]
pub fn get_field_history(
    state: State<AppPaths>,
    media_id: i64,
    field_name: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "get_field_history",
        json!({ "media_id": media_id, "field_name": field_name }),
    )
}

// ---------------------------------------------------------------------
// Metadata Engine — duplicates, integrity & import log (Part 6:
// DUPLICATE DETECTION, IMPORT MODES / Verification Scan, IMPORT LOG)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn find_possible_duplicates(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "find_possible_duplicates", json!({}))
}

#[tauri::command]
pub fn verify_media_files(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "verify_media_files", json!({}))
}

#[tauri::command]
pub fn list_missing_media(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_missing_media", json!({}))
}

#[tauri::command]
pub fn list_import_runs(state: State<AppPaths>, limit: Option<i64>) -> Result<Value, String> {
    run(&state, "list_import_runs", json!({ "limit": limit.unwrap_or(20) }))
}

// ---------------------------------------------------------------------
// Artwork — posters/backdrops/gallery/thumbnails (Part 6: ARTWORK
// ENGINE, CUSTOM ARTWORK, MULTIPLE ARTWORKS, GALLERY, THUMBNAIL ENGINE)
//
// `source_path` here is a path already on disk — the intended flow is
// the native file-picker dialog (`@tauri-apps/plugin-dialog`) handing
// back a path, which is then passed straight through. Drag & drop and
// paste-from-clipboard both end up needing raw bytes over the wire
// instead of a path, which is a reasonable next slice on top of this.
// ---------------------------------------------------------------------

#[tauri::command]
pub fn add_artwork(
    state: State<AppPaths>,
    media_id: i64,
    artwork_type: String,
    source_path: String,
    set_as_favorite: Option<bool>,
) -> Result<Value, String> {
    run(
        &state,
        "add_artwork",
        json!({
            "media_id": media_id,
            "artwork_type": artwork_type,
            "source_path": source_path,
            "set_as_favorite": set_as_favorite.unwrap_or(true),
        }),
    )
}

#[tauri::command]
pub fn list_artwork(
    state: State<AppPaths>,
    media_id: i64,
    artwork_type: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "list_artwork",
        json!({ "media_id": media_id, "artwork_type": artwork_type }),
    )
}

#[tauri::command]
pub fn set_favorite_artwork(
    state: State<AppPaths>,
    media_id: i64,
    artwork_id: i64,
) -> Result<Value, String> {
    run(
        &state,
        "set_favorite_artwork",
        json!({ "media_id": media_id, "artwork_id": artwork_id }),
    )
}

#[tauri::command]
pub fn remove_artwork(state: State<AppPaths>, artwork_id: i64) -> Result<Value, String> {
    run(&state, "remove_artwork", json!({ "artwork_id": artwork_id }))
}

#[tauri::command]
pub fn add_gallery_image(
    state: State<AppPaths>,
    media_id: i64,
    source_path: String,
    caption: Option<String>,
    note: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "add_gallery_image",
        json!({ "media_id": media_id, "source_path": source_path, "caption": caption, "note": note }),
    )
}

#[tauri::command]
pub fn list_gallery(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_gallery", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn remove_gallery_image(state: State<AppPaths>, gallery_image_id: i64) -> Result<Value, String> {
    run(&state, "remove_gallery_image", json!({ "gallery_image_id": gallery_image_id }))
}

#[tauri::command]
pub fn toggle_gallery_favorite(state: State<AppPaths>, gallery_image_id: i64) -> Result<Value, String> {
    run(&state, "toggle_gallery_favorite", json!({ "gallery_image_id": gallery_image_id }))
}

#[tauri::command]
pub fn generate_thumbnail(
    state: State<AppPaths>,
    source_path: String,
    max_size: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "generate_thumbnail",
        json!({ "source_path": source_path, "max_size": max_size.unwrap_or(320) }),
    )
}

/// Resolves thumbnails for many source paths in a single Python process,
/// instead of one subprocess spawn per grid card — see
/// `generate_thumbnails_batch`'s docstring in `artwork/service.py`.
#[tauri::command]
pub fn generate_thumbnails_batch(
    state: State<AppPaths>,
    source_paths: Vec<String>,
    max_size: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "generate_thumbnails_batch",
        json!({ "source_paths": source_paths, "max_size": max_size.unwrap_or(320) }),
    )
}

// ---------------------------------------------------------------------
// Journal & Memories (Part 7: JOURNAL MODE, MEMORIES) — "Media changes
// very little. People change constantly." Journal entries and
// Memories share one table (`entry_type` tells them apart); both get
// the same edit-history treatment as Notes.
// ---------------------------------------------------------------------

#[tauri::command]
pub fn add_journal_entry(
    state: State<AppPaths>,
    media_id: i64,
    content: String,
    entry_type: Option<String>,
    title: Option<String>,
    entry_date: Option<String>,
    mood: Option<String>,
    rating_snapshot: Option<f64>,
) -> Result<Value, String> {
    run(
        &state,
        "add_journal_entry",
        json!({
            "media_id": media_id,
            "content": content,
            "entry_type": entry_type.unwrap_or_else(|| "journal".to_string()),
            "title": title,
            "entry_date": entry_date,
            "mood": mood,
            "rating_snapshot": rating_snapshot,
        }),
    )
}

#[tauri::command]
pub fn get_journal_entry(state: State<AppPaths>, entry_id: i64) -> Result<Value, String> {
    run(&state, "get_journal_entry", json!({ "entry_id": entry_id }))
}

#[tauri::command]
pub fn list_journal_entries(
    state: State<AppPaths>,
    media_id: i64,
    entry_type: Option<String>,
) -> Result<Value, String> {
    run(&state, "list_journal_entries", json!({ "media_id": media_id, "entry_type": entry_type }))
}

#[tauri::command]
pub fn edit_journal_entry(state: State<AppPaths>, entry_id: i64, content: String) -> Result<Value, String> {
    run(&state, "edit_journal_entry", json!({ "entry_id": entry_id, "content": content }))
}

#[tauri::command]
pub fn get_journal_entry_revisions(state: State<AppPaths>, entry_id: i64) -> Result<Value, String> {
    run(&state, "get_journal_entry_revisions", json!({ "entry_id": entry_id }))
}

#[tauri::command]
pub fn tag_journal_entry(state: State<AppPaths>, entry_id: i64, tag_name: String) -> Result<Value, String> {
    run(&state, "tag_journal_entry", json!({ "entry_id": entry_id, "tag_name": tag_name }))
}

#[tauri::command]
pub fn list_tags_for_journal_entry(state: State<AppPaths>, entry_id: i64) -> Result<Value, String> {
    run(&state, "list_tags_for_journal_entry", json!({ "entry_id": entry_id }))
}

// ---------------------------------------------------------------------
// Quotes (Part 7: QUOTES — "Quotes deserve their own entity.")
// ---------------------------------------------------------------------

#[tauri::command]
pub fn add_quote(
    state: State<AppPaths>,
    media_id: i64,
    quote_text: String,
    timestamp_seconds: Option<i64>,
    speaker: Option<String>,
    context: Option<String>,
    personal_thoughts: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "add_quote",
        json!({
            "media_id": media_id,
            "quote_text": quote_text,
            "timestamp_seconds": timestamp_seconds,
            "speaker": speaker,
            "context": context,
            "personal_thoughts": personal_thoughts,
        }),
    )
}

#[tauri::command]
pub fn get_quote(state: State<AppPaths>, quote_id: i64) -> Result<Value, String> {
    run(&state, "get_quote", json!({ "quote_id": quote_id }))
}

#[tauri::command]
pub fn list_quotes(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_quotes", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn edit_quote(state: State<AppPaths>, quote_id: i64, quote_text: String) -> Result<Value, String> {
    run(&state, "edit_quote", json!({ "quote_id": quote_id, "quote_text": quote_text }))
}

#[tauri::command]
pub fn get_quote_revisions(state: State<AppPaths>, quote_id: i64) -> Result<Value, String> {
    run(&state, "get_quote_revisions", json!({ "quote_id": quote_id }))
}

#[tauri::command]
pub fn toggle_quote_favorite(state: State<AppPaths>, quote_id: i64) -> Result<Value, String> {
    run(&state, "toggle_quote_favorite", json!({ "quote_id": quote_id }))
}

// ---------------------------------------------------------------------
// Favorite scenes (Part 7: FAVORITE SCENES — "not bookmarks... they
// represent memorable moments.")
// ---------------------------------------------------------------------

#[tauri::command]
pub fn add_favorite_scene(
    state: State<AppPaths>,
    media_id: i64,
    timestamp_seconds: Option<i64>,
    scene_name: Option<String>,
    screenshot_path: Option<String>,
    reason: Option<String>,
    personal_notes: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "add_favorite_scene",
        json!({
            "media_id": media_id,
            "timestamp_seconds": timestamp_seconds,
            "scene_name": scene_name,
            "screenshot_path": screenshot_path,
            "reason": reason,
            "personal_notes": personal_notes,
        }),
    )
}

#[tauri::command]
pub fn get_favorite_scene(state: State<AppPaths>, scene_id: i64) -> Result<Value, String> {
    run(&state, "get_favorite_scene", json!({ "scene_id": scene_id }))
}

#[tauri::command]
pub fn list_favorite_scenes(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_favorite_scenes", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn remove_favorite_scene(state: State<AppPaths>, scene_id: i64) -> Result<Value, String> {
    run(&state, "remove_favorite_scene", json!({ "scene_id": scene_id }))
}

// ---------------------------------------------------------------------
// Export (Part 7: EXPORT — "The exported files should remain readable
// without Dorwy.")
// ---------------------------------------------------------------------

#[tauri::command]
pub fn export_media_knowledge(
    state: State<AppPaths>,
    media_id: i64,
    format: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "export_media_knowledge",
        json!({ "media_id": media_id, "format": format.unwrap_or_else(|| "markdown".to_string()) }),
    )
}

#[tauri::command]
pub fn export_media_knowledge_to_file(
    state: State<AppPaths>,
    media_id: i64,
    target_path: String,
    format: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "export_media_knowledge_to_file",
        json!({
            "media_id": media_id,
            "target_path": target_path,
            "format": format.unwrap_or_else(|| "markdown".to_string()),
        }),
    )
}

// ---------------------------------------------------------------------
// Snapshots (Part 8: SNAPSHOTS — "Snapshots preserve the complete state
// of a media page... Snapshots simply preserve milestones.")
// ---------------------------------------------------------------------

#[tauri::command]
pub fn create_snapshot(
    state: State<AppPaths>,
    media_id: i64,
    snapshot_type: Option<String>,
    trigger: Option<String>,
    label: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "create_snapshot",
        json!({
            "media_id": media_id,
            "snapshot_type": snapshot_type.unwrap_or_else(|| "manual".to_string()),
            "trigger": trigger,
            "label": label,
        }),
    )
}

#[tauri::command]
pub fn get_snapshot(state: State<AppPaths>, snapshot_id: i64) -> Result<Value, String> {
    run(&state, "get_snapshot", json!({ "snapshot_id": snapshot_id }))
}

#[tauri::command]
pub fn list_snapshots(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "list_snapshots", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn compare_snapshots(
    state: State<AppPaths>,
    snapshot_id_a: i64,
    snapshot_id_b: i64,
) -> Result<Value, String> {
    run(
        &state,
        "compare_snapshots",
        json!({ "snapshot_id_a": snapshot_id_a, "snapshot_id_b": snapshot_id_b }),
    )
}

// ---------------------------------------------------------------------
// Notifications (Part 8: NOTIFICATION SYSTEM — "Notifications should
// never interrupt the user... quietly appear and disappear.")
// ---------------------------------------------------------------------

#[tauri::command]
pub fn list_notifications(
    state: State<AppPaths>,
    unread_only: Option<bool>,
    limit: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "list_notifications",
        json!({
            "unread_only": unread_only.unwrap_or(false),
            "limit": limit.unwrap_or(50),
        }),
    )
}

#[tauri::command]
pub fn count_unread_notifications(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "count_unread_notifications", json!({}))
}

#[tauri::command]
pub fn mark_notification_read(state: State<AppPaths>, notification_id: i64) -> Result<Value, String> {
    run(&state, "mark_notification_read", json!({ "notification_id": notification_id }))
}

#[tauri::command]
pub fn mark_all_notifications_read(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "mark_all_notifications_read", json!({}))
}

#[tauri::command]
pub fn get_notification_preferences(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_notification_preferences", json!({}))
}

#[tauri::command]
pub fn set_notification_preference(
    state: State<AppPaths>,
    category: String,
    enabled: bool,
) -> Result<Value, String> {
    run(
        &state,
        "set_notification_preference",
        json!({ "category": category, "enabled": enabled }),
    )
}

#[tauri::command]
pub fn get_quiet_mode(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_quiet_mode", json!({}))
}

#[tauri::command]
pub fn set_quiet_mode(
    state: State<AppPaths>,
    enabled: Option<bool>,
    schedule: Option<Value>,
) -> Result<Value, String> {
    run(
        &state,
        "set_quiet_mode",
        json!({ "enabled": enabled, "schedule": schedule }),
    )
}

#[tauri::command]
pub fn list_anniversaries(
    state: State<AppPaths>,
    on_date: Option<String>,
    window_days: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "list_anniversaries",
        json!({
            "on_date": on_date,
            "window_days": window_days.unwrap_or(3),
        }),
    )
}

#[tauri::command]
pub fn list_journal_memories(
    state: State<AppPaths>,
    on_date: Option<String>,
    window_days: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "list_journal_memories",
        json!({
            "on_date": on_date,
            "window_days": window_days.unwrap_or(3),
        }),
    )
}

// Part 8: DAILY DIGEST. Called two ways: automatically, from the
// existing 15-minute polling thread in main.rs's .setup() (force =
// false — the once-a-day gate in notifications/digest.py is what
// keeps this from firing every 15 minutes, not this command), and
// manually, from the Settings view's "Check digest now" button
// (force = true). Same command either way, same as
// run_due_scheduled_rules.
#[tauri::command]
pub fn run_daily_digest(state: State<AppPaths>, force: Option<bool>) -> Result<Value, String> {
    run(&state, "run_daily_digest", json!({ "force": force.unwrap_or(false) }))
}

// ---------------------------------------------------------------------
// Automation Engine (Part 9: AUTOMATION ENGINE, EVENT SYSTEM &
// PRODUCTIVITY WORKFLOWS — "Every automation rule follows: Trigger,
// Conditions, Actions.")
// ---------------------------------------------------------------------

#[tauri::command]
pub fn create_automation_rule(
    state: State<AppPaths>,
    name: String,
    trigger: String,
    actions: Value,
    conditions: Option<Value>,
    description: Option<String>,
    group_name: Option<String>,
    priority: Option<String>,
    sort_order: Option<i64>,
    trigger_config: Option<Value>,
    enabled: Option<bool>,
) -> Result<Value, String> {
    run(
        &state,
        "create_automation_rule",
        json!({
            "name": name,
            "trigger": trigger,
            "actions": actions,
            "conditions": conditions,
            "description": description,
            "group_name": group_name,
            "priority": priority.unwrap_or_else(|| "normal".to_string()),
            "sort_order": sort_order.unwrap_or(0),
            "trigger_config": trigger_config,
            "enabled": enabled.unwrap_or(true),
        }),
    )
}

#[tauri::command]
pub fn get_automation_rule(state: State<AppPaths>, rule_id: i64) -> Result<Value, String> {
    run(&state, "get_automation_rule", json!({ "rule_id": rule_id }))
}

#[tauri::command]
pub fn list_automation_rules(
    state: State<AppPaths>,
    group_name: Option<String>,
    enabled_only: Option<bool>,
) -> Result<Value, String> {
    run(
        &state,
        "list_automation_rules",
        json!({ "group_name": group_name, "enabled_only": enabled_only.unwrap_or(false) }),
    )
}

fn camel_to_snake(key: &str) -> String {
    let mut out = String::with_capacity(key.len() + 4);
    for (idx, ch) in key.chars().enumerate() {
        if ch.is_ascii_uppercase() {
            if idx > 0 {
                out.push('_');
            }
            out.push(ch.to_ascii_lowercase());
        } else {
            out.push(ch);
        }
    }
    out
}

fn normalize_automation_update_payload(rule_id: i64, fields: Value) -> Value {
    let mut payload = serde_json::Map::new();
    if let Value::Object(map) = fields {
        for (key, value) in map {
            payload.insert(camel_to_snake(&key), value);
        }
    }
    payload.insert("rule_id".to_string(), json!(rule_id));
    Value::Object(payload)
}

#[tauri::command]
pub fn update_automation_rule(state: State<AppPaths>, rule_id: i64, fields: Value) -> Result<Value, String> {
    // Convert camelCase TS field names (groupName, sortOrder, triggerConfig)
    // to Python snake_case before merging into the command args alongside rule_id.
    let payload = normalize_automation_update_payload(rule_id, fields);
    run(&state, "update_automation_rule", payload)
}

#[tauri::command]
pub fn enable_automation_rule(state: State<AppPaths>, rule_id: i64) -> Result<Value, String> {
    run(&state, "enable_automation_rule", json!({ "rule_id": rule_id }))
}

#[tauri::command]
pub fn disable_automation_rule(state: State<AppPaths>, rule_id: i64) -> Result<Value, String> {
    run(&state, "disable_automation_rule", json!({ "rule_id": rule_id }))
}

#[tauri::command]
pub fn delete_automation_rule(state: State<AppPaths>, rule_id: i64) -> Result<Value, String> {
    run(&state, "delete_automation_rule", json!({ "rule_id": rule_id }))
}

#[tauri::command]
pub fn duplicate_automation_rule(
    state: State<AppPaths>,
    rule_id: i64,
    new_name: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "duplicate_automation_rule",
        json!({ "rule_id": rule_id, "new_name": new_name }),
    )
}

#[tauri::command]
pub fn export_automation_rule(state: State<AppPaths>, rule_id: i64) -> Result<Value, String> {
    run(&state, "export_automation_rule", json!({ "rule_id": rule_id }))
}

#[tauri::command]
pub fn import_automation_rule(state: State<AppPaths>, rule_data: Value) -> Result<Value, String> {
    run(&state, "import_automation_rule", json!({ "rule_data": rule_data }))
}

#[tauri::command]
pub fn test_automation_rule(state: State<AppPaths>, rule_id: i64, media_id: i64) -> Result<Value, String> {
    run(
        &state,
        "test_automation_rule",
        json!({ "rule_id": rule_id, "media_id": media_id }),
    )
}

#[tauri::command]
pub fn list_automation_rule_runs(
    state: State<AppPaths>,
    rule_id: Option<i64>,
    media_id: Option<i64>,
    limit: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "list_automation_rule_runs",
        json!({ "rule_id": rule_id, "media_id": media_id, "limit": limit.unwrap_or(50) }),
    )
}

#[tauri::command]
pub fn clear_automation_rule_runs(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "clear_automation_rule_runs", json!({}))
}

#[tauri::command]
pub fn run_due_scheduled_rules(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "run_due_scheduled_rules", json!({}))
}

// ---------------------------------------------------------------------
// Command Palette — aliases, favorites, usage, recent items (Part 10)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn add_command_alias(state: State<AppPaths>, alias: String, command_id: String) -> Result<Value, String> {
    run(&state, "add_command_alias", json!({ "alias": alias, "command_id": command_id }))
}

#[tauri::command]
pub fn remove_command_alias(state: State<AppPaths>, alias: String) -> Result<Value, String> {
    run(&state, "remove_command_alias", json!({ "alias": alias }))
}

#[tauri::command]
pub fn list_command_aliases(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_command_aliases", json!({}))
}

#[tauri::command]
pub fn resolve_command_alias(state: State<AppPaths>, alias: String) -> Result<Value, String> {
    run(&state, "resolve_command_alias", json!({ "alias": alias }))
}

#[tauri::command]
pub fn favorite_command(state: State<AppPaths>, command_id: String) -> Result<Value, String> {
    run(&state, "favorite_command", json!({ "command_id": command_id }))
}

#[tauri::command]
pub fn unfavorite_command(state: State<AppPaths>, command_id: String) -> Result<Value, String> {
    run(&state, "unfavorite_command", json!({ "command_id": command_id }))
}

#[tauri::command]
pub fn list_favorite_commands(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_favorite_commands", json!({}))
}

#[tauri::command]
pub fn record_command_execution(state: State<AppPaths>, command_id: String) -> Result<Value, String> {
    run(&state, "record_command_execution", json!({ "command_id": command_id }))
}

#[tauri::command]
pub fn list_recent_commands(state: State<AppPaths>, limit: Option<i64>) -> Result<Value, String> {
    run(&state, "list_recent_commands", json!({ "limit": limit.unwrap_or(10) }))
}

#[tauri::command]
pub fn list_frequent_commands(state: State<AppPaths>, limit: Option<i64>) -> Result<Value, String> {
    run(&state, "list_frequent_commands", json!({ "limit": limit.unwrap_or(10) }))
}

#[tauri::command]
pub fn record_recent_item(
    state: State<AppPaths>,
    item_type: String,
    item_id: String,
    item_label: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "record_recent_item",
        json!({ "item_type": item_type, "item_id": item_id, "item_label": item_label }),
    )
}

#[tauri::command]
pub fn list_recent_items(
    state: State<AppPaths>,
    item_type: Option<String>,
    limit: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "list_recent_items",
        json!({ "item_type": item_type, "limit": limit.unwrap_or(10) }),
    )
}

// ---------------------------------------------------------------------
// Shortcuts (Part 10: KEYBOARD SHORTCUTS, SHORTCUT MANAGER)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn get_shortcuts(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_shortcuts", json!({}))
}

#[tauri::command]
pub fn set_shortcut(state: State<AppPaths>, action_id: String, key_combo: String) -> Result<Value, String> {
    run(&state, "set_shortcut", json!({ "action_id": action_id, "key_combo": key_combo }))
}

#[tauri::command]
pub fn reset_shortcut(state: State<AppPaths>, action_id: String) -> Result<Value, String> {
    run(&state, "reset_shortcut", json!({ "action_id": action_id }))
}

#[tauri::command]
pub fn reset_all_shortcuts(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "reset_all_shortcuts", json!({}))
}

#[tauri::command]
pub fn detect_shortcut_conflicts(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "detect_shortcut_conflicts", json!({}))
}

#[tauri::command]
pub fn export_shortcuts(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "export_shortcuts", json!({}))
}

#[tauri::command]
pub fn import_shortcuts(state: State<AppPaths>, profile_json: String) -> Result<Value, String> {
    run(&state, "import_shortcuts", json!({ "profile_json": profile_json }))
}

// ---------------------------------------------------------------------
// Workspace Layouts (Part 10: COMMAND PALETTE & PRODUCTIVITY — "Recent
// Workspaces", "Switch Workspace")
// ---------------------------------------------------------------------

#[tauri::command]
pub fn create_workspace(
    state: State<AppPaths>,
    name: String,
    sidebar_collapsed: String,
    thumbnail_size: String,
) -> Result<Value, String> {
    run(
        &state,
        "create_workspace",
        json!({ "name": name, "sidebar_collapsed": sidebar_collapsed, "thumbnail_size": thumbnail_size }),
    )
}

#[tauri::command]
pub fn get_workspace(state: State<AppPaths>, workspace_id: i64) -> Result<Value, String> {
    run(&state, "get_workspace", json!({ "workspace_id": workspace_id }))
}

#[tauri::command]
pub fn list_workspaces(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_workspaces", json!({}))
}

#[tauri::command]
pub fn rename_workspace(state: State<AppPaths>, workspace_id: i64, new_name: String) -> Result<Value, String> {
    run(&state, "rename_workspace", json!({ "workspace_id": workspace_id, "new_name": new_name }))
}

#[tauri::command]
pub fn update_workspace(
    state: State<AppPaths>,
    workspace_id: i64,
    sidebar_collapsed: Option<String>,
    thumbnail_size: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "update_workspace",
        json!({
            "workspace_id": workspace_id,
            "sidebar_collapsed": sidebar_collapsed,
            "thumbnail_size": thumbnail_size,
        }),
    )
}

#[tauri::command]
pub fn delete_workspace(state: State<AppPaths>, workspace_id: i64) -> Result<Value, String> {
    run(&state, "delete_workspace", json!({ "workspace_id": workspace_id }))
}

#[tauri::command]
pub fn switch_workspace(state: State<AppPaths>, workspace_id: i64) -> Result<Value, String> {
    run(&state, "switch_workspace", json!({ "workspace_id": workspace_id }))
}

// ---------------------------------------------------------------------
// Bulk actions over a multi-selection (Part 10: MULTI-SELECTION, BULK ACTIONS)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn bulk_add_tag(state: State<AppPaths>, media_ids: Vec<i64>, tag_name: String) -> Result<Value, String> {
    run(&state, "bulk_add_tag", json!({ "media_ids": media_ids, "tag_name": tag_name }))
}

#[tauri::command]
pub fn bulk_remove_tag(state: State<AppPaths>, media_ids: Vec<i64>, tag_name: String) -> Result<Value, String> {
    run(&state, "bulk_remove_tag", json!({ "media_ids": media_ids, "tag_name": tag_name }))
}

#[tauri::command]
pub fn bulk_set_favorite(state: State<AppPaths>, media_ids: Vec<i64>, value: bool) -> Result<Value, String> {
    run(&state, "bulk_set_favorite", json!({ "media_ids": media_ids, "value": value }))
}

#[tauri::command]
pub fn bulk_set_pinned(state: State<AppPaths>, media_ids: Vec<i64>, value: bool) -> Result<Value, String> {
    run(&state, "bulk_set_pinned", json!({ "media_ids": media_ids, "value": value }))
}

#[tauri::command]
pub fn bulk_set_archived(state: State<AppPaths>, media_ids: Vec<i64>, value: bool) -> Result<Value, String> {
    run(&state, "bulk_set_archived", json!({ "media_ids": media_ids, "value": value }))
}

#[tauri::command]
pub fn bulk_add_to_collection(
    state: State<AppPaths>,
    media_ids: Vec<i64>,
    collection_id: i64,
) -> Result<Value, String> {
    run(
        &state,
        "bulk_add_to_collection",
        json!({ "media_ids": media_ids, "collection_id": collection_id }),
    )
}

#[tauri::command]
pub fn bulk_create_snapshot(
    state: State<AppPaths>,
    media_ids: Vec<i64>,
    label: Option<String>,
) -> Result<Value, String> {
    run(&state, "bulk_create_snapshot", json!({ "media_ids": media_ids, "label": label }))
}

#[tauri::command]
pub fn bulk_verify_metadata(state: State<AppPaths>, media_ids: Vec<i64>) -> Result<Value, String> {
    run(&state, "bulk_verify_metadata", json!({ "media_ids": media_ids }))
}

// ---------------------------------------------------------------------
// Undo / redo (Part 10: UNDO & REDO)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn undo(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "undo", json!({}))
}

#[tauri::command]
pub fn redo(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "redo", json!({}))
}

#[tauri::command]
pub fn get_undo_state(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_undo_state", json!({}))
}

// ---------------------------------------------------------------------
// Identity, links & knowledge graph (Part 11)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn get_or_create_uuid(state: State<AppPaths>, entity_type: String, entity_id: i64) -> Result<Value, String> {
    run(&state, "get_or_create_uuid", json!({ "entity_type": entity_type, "entity_id": entity_id }))
}

#[tauri::command]
pub fn resolve_uuid(state: State<AppPaths>, uuid_value: String) -> Result<Value, String> {
    run(&state, "resolve_uuid", json!({ "uuid_value": uuid_value }))
}

#[tauri::command]
pub fn add_alias(state: State<AppPaths>, entity_type: String, entity_id: i64, alias: String) -> Result<Value, String> {
    run(&state, "add_alias", json!({ "entity_type": entity_type, "entity_id": entity_id, "alias": alias }))
}

#[tauri::command]
pub fn remove_alias(state: State<AppPaths>, entity_type: String, entity_id: i64, alias: String) -> Result<Value, String> {
    run(&state, "remove_alias", json!({ "entity_type": entity_type, "entity_id": entity_id, "alias": alias }))
}

#[tauri::command]
pub fn list_aliases(state: State<AppPaths>, entity_type: String, entity_id: i64) -> Result<Value, String> {
    run(&state, "list_aliases", json!({ "entity_type": entity_type, "entity_id": entity_id }))
}

#[tauri::command]
pub fn resolve_link(state: State<AppPaths>, text: String) -> Result<Value, String> {
    run(&state, "resolve_link", json!({ "text": text }))
}

#[tauri::command]
pub fn add_relationship(
    state: State<AppPaths>,
    source_type: String,
    source_id: i64,
    target_type: String,
    target_id: i64,
    relationship_type: String,
) -> Result<Value, String> {
    run(
        &state,
        "add_relationship",
        json!({
            "source_type": source_type,
            "source_id": source_id,
            "target_type": target_type,
            "target_id": target_id,
            "relationship_type": relationship_type,
        }),
    )
}

#[tauri::command]
pub fn remove_relationship(
    state: State<AppPaths>,
    source_type: String,
    source_id: i64,
    target_type: String,
    target_id: i64,
    relationship_type: String,
) -> Result<Value, String> {
    run(
        &state,
        "remove_relationship",
        json!({
            "source_type": source_type,
            "source_id": source_id,
            "target_type": target_type,
            "target_id": target_id,
            "relationship_type": relationship_type,
        }),
    )
}

#[tauri::command]
pub fn list_relationships(state: State<AppPaths>, source_type: String, source_id: i64) -> Result<Value, String> {
    run(&state, "list_relationships", json!({ "source_type": source_type, "source_id": source_id }))
}

#[tauri::command]
pub fn list_backlinks(state: State<AppPaths>, target_type: String, target_id: i64) -> Result<Value, String> {
    run(&state, "list_backlinks", json!({ "target_type": target_type, "target_id": target_id }))
}

#[tauri::command]
pub fn validate_references(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "validate_references", json!({}))
}

#[tauri::command]
pub fn repair_broken_references(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "repair_broken_references", json!({}))
}

#[tauri::command]
pub fn rename_media(state: State<AppPaths>, media_id: i64, new_title: String) -> Result<Value, String> {
    run(&state, "rename_media", json!({ "media_id": media_id, "new_title": new_title }))
}

/// Imported-root management — Settings → Library. Every folder ever
/// imported, so a wrong path can be undone without reinstalling.
#[tauri::command]
pub fn list_imported_roots(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_imported_roots", json!({}))
}

#[tauri::command]
pub fn preview_remove_imported_root(state: State<AppPaths>, root: String) -> Result<Value, String> {
    run(&state, "preview_remove_imported_root", json!({ "root": root }))
}

#[tauri::command]
pub fn remove_imported_root(state: State<AppPaths>, root: String) -> Result<Value, String> {
    run(&state, "remove_imported_root", json!({ "root": root }))
}

#[tauri::command]
pub fn trash_media(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "trash_media", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn restore_media(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "restore_media", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn list_trash(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_trash", json!({}))
}

/// Restore many trashed items at once — the one-click recovery when a
/// whole imported folder was removed by mistake.
#[tauri::command]
pub fn bulk_restore_media(state: State<AppPaths>, media_ids: Vec<i64>) -> Result<Value, String> {
    run(&state, "bulk_restore_media", json!({ "media_ids": media_ids }))
}

/// Settings → General checkboxes: read straight from the library's
/// settings table so startup behavior applies before the webview runs.
#[tauri::command]
pub fn get_window_settings(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "all_settings", json!({}))
}

/// Was this folder imported and then removed (items restorable)?
/// Feeds the removed-root notice on a section's empty state.
#[tauri::command]
pub fn removed_root_info(state: State<AppPaths>, root: String) -> Result<Value, String> {
    run(&state, "removed_root_info", json!({ "root": root }))
}

/// Every imported folder whose media is currently in the Trash — the
/// section empty states check their media type against this list.
#[tauri::command]
pub fn list_removed_roots(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_removed_roots", json!({}))
}

#[tauri::command]
pub fn purge_trashed_media(
    state: State<AppPaths>,
    media_id: i64,
    delete_files: Option<bool>,
) -> Result<Value, String> {
    // delete_files=false (the default): database-only — the media files
    // on disk stay untouched. delete_files=true: also send the tracked
    // files to the OS Recycle Bin. The Trash view presents exactly this
    // choice to the user.
    run(
        &state,
        "purge_trashed_media",
        json!({ "media_id": media_id, "delete_files": delete_files.unwrap_or(false) }),
    )
}

/// Empty the whole trash in one go — same two scopes as the single-item
/// purge: database-only by default, or files to the Recycle Bin too.
#[tauri::command]
pub fn purge_all_trashed_media(
    state: State<AppPaths>,
    delete_files: Option<bool>,
) -> Result<Value, String> {
    run(
        &state,
        "purge_all_trashed_media",
        json!({ "delete_files": delete_files.unwrap_or(false) }),
    )
}

#[tauri::command]
pub fn merge_tags(state: State<AppPaths>, source_tag_id: i64, target_tag_id: i64) -> Result<Value, String> {
    run(&state, "merge_tags", json!({ "source_tag_id": source_tag_id, "target_tag_id": target_tag_id }))
}

#[tauri::command]
pub fn merge_collections(
    state: State<AppPaths>,
    source_collection_id: i64,
    target_collection_id: i64,
) -> Result<Value, String> {
    run(
        &state,
        "merge_collections",
        json!({ "source_collection_id": source_collection_id, "target_collection_id": target_collection_id }),
    )
}

#[tauri::command]
pub fn merge_people(state: State<AppPaths>, source_person_id: i64, target_person_id: i64) -> Result<Value, String> {
    run(&state, "merge_people", json!({ "source_person_id": source_person_id, "target_person_id": target_person_id }))
}

// ---------------------------------------------------------------------
// Insights Engine — profiles, trends, importance score, analytics (Part 12)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn get_media_profile(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_media_profile", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn get_rating_trend(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_rating_trend", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn get_personal_importance_score(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_personal_importance_score", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn set_personal_importance_enabled(state: State<AppPaths>, enabled: bool) -> Result<Value, String> {
    run(&state, "set_personal_importance_enabled", json!({ "enabled": enabled }))
}

#[tauri::command]
pub fn get_activity_timeline(state: State<AppPaths>, media_id: Option<i64>) -> Result<Value, String> {
    run(&state, "get_activity_timeline", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn get_learning_insights(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_learning_insights", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn get_music_insights(state: State<AppPaths>, media_id: Option<i64>) -> Result<Value, String> {
    run(&state, "get_music_insights", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn get_movie_insights(state: State<AppPaths>, media_id: i64) -> Result<Value, String> {
    run(&state, "get_movie_insights", json!({ "media_id": media_id }))
}

#[tauri::command]
pub fn get_library_insights(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_library_insights", json!({}))
}

#[tauri::command]
pub fn get_collection_insights(state: State<AppPaths>, collection_id: i64) -> Result<Value, String> {
    run(&state, "get_collection_insights", json!({ "collection_id": collection_id }))
}

#[tauri::command]
pub fn get_tag_insights(state: State<AppPaths>, tag_id: i64) -> Result<Value, String> {
    run(&state, "get_tag_insights", json!({ "tag_id": tag_id }))
}

#[tauri::command]
pub fn export_insights_report(
    state: State<AppPaths>,
    scope: String,
    target_id: Option<i64>,
    format: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "export_insights_report",
        json!({ "scope": scope, "target_id": target_id, "format": format.unwrap_or_else(|| "markdown".to_string()) }),
    )
}

#[tauri::command]
pub fn export_insights_report_to_file(
    state: State<AppPaths>,
    scope: String,
    target_path: String,
    target_id: Option<i64>,
    format: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "export_insights_report_to_file",
        json!({
            "scope": scope,
            "target_path": target_path,
            "target_id": target_id,
            "format": format.unwrap_or_else(|| "markdown".to_string()),
        }),
    )
}

// ---------------------------------------------------------------------
// Job Queue (Part 13)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn create_job(
    state: State<AppPaths>,
    job_type: String,
    category: String,
    payload: Option<Value>,
    priority: Option<String>,
    depends_on_job_id: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "create_job",
        json!({
            "job_type": job_type,
            "category": category,
            "payload": payload,
            "priority": priority.unwrap_or_else(|| "normal".to_string()),
            "depends_on_job_id": depends_on_job_id,
        }),
    )
}

#[tauri::command]
pub fn get_job(state: State<AppPaths>, job_id: i64) -> Result<Value, String> {
    run(&state, "get_job", json!({ "job_id": job_id }))
}

#[tauri::command]
pub fn list_jobs(
    state: State<AppPaths>,
    status: Option<String>,
    category: Option<String>,
    limit: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "list_jobs",
        json!({ "status": status, "category": category, "limit": limit.unwrap_or(50) }),
    )
}

#[tauri::command]
pub fn run_job(state: State<AppPaths>, job_id: i64) -> Result<Value, String> {
    run(&state, "run_job", json!({ "job_id": job_id }))
}

#[tauri::command]
pub fn pause_job(state: State<AppPaths>, job_id: i64) -> Result<Value, String> {
    run(&state, "pause_job", json!({ "job_id": job_id }))
}

#[tauri::command]
pub fn resume_job(state: State<AppPaths>, job_id: i64) -> Result<Value, String> {
    run(&state, "resume_job", json!({ "job_id": job_id }))
}

#[tauri::command]
pub fn cancel_job(state: State<AppPaths>, job_id: i64) -> Result<Value, String> {
    run(&state, "cancel_job", json!({ "job_id": job_id }))
}

#[tauri::command]
pub fn retry_job(state: State<AppPaths>, job_id: i64) -> Result<Value, String> {
    run(&state, "retry_job", json!({ "job_id": job_id }))
}

#[tauri::command]
pub fn duplicate_job(state: State<AppPaths>, job_id: i64) -> Result<Value, String> {
    run(&state, "duplicate_job", json!({ "job_id": job_id }))
}

#[tauri::command]
pub fn set_job_priority(state: State<AppPaths>, job_id: i64, priority: String) -> Result<Value, String> {
    run(&state, "set_job_priority", json!({ "job_id": job_id, "priority": priority }))
}

#[tauri::command]
pub fn delete_job(state: State<AppPaths>, job_id: i64) -> Result<Value, String> {
    run(&state, "delete_job", json!({ "job_id": job_id }))
}

#[tauri::command]
pub fn clear_finished_jobs(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "clear_finished_jobs", json!({}))
}

#[tauri::command]
pub fn list_job_logs(state: State<AppPaths>, job_id: i64) -> Result<Value, String> {
    run(&state, "list_job_logs", json!({ "job_id": job_id }))
}

#[tauri::command]
pub fn export_job_log(state: State<AppPaths>, job_id: i64) -> Result<Value, String> {
    run(&state, "export_job_log", json!({ "job_id": job_id }))
}

#[tauri::command]
pub fn delete_job_log(state: State<AppPaths>, job_id: i64) -> Result<Value, String> {
    run(&state, "delete_job_log", json!({ "job_id": job_id }))
}

// ---------------------------------------------------------------------
// Resource Manager: usage, limits, cache, database maintenance (Part 13)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn get_resource_usage(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_resource_usage", json!({}))
}

#[tauri::command]
pub fn get_resource_limits(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_resource_limits", json!({}))
}

#[tauri::command]
pub fn set_resource_limit(state: State<AppPaths>, key: String, value: String) -> Result<Value, String> {
    run(&state, "set_resource_limit", json!({ "key": key, "value": value }))
}

#[tauri::command]
pub fn get_cache_breakdown(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_cache_breakdown", json!({}))
}

#[tauri::command]
pub fn clear_cache(state: State<AppPaths>, subfolder: Option<String>) -> Result<Value, String> {
    run(&state, "clear_cache", json!({ "subfolder": subfolder }))
}

#[tauri::command]
pub fn run_integrity_check(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "run_integrity_check", json!({}))
}

#[tauri::command]
pub fn optimize_database(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "optimize_database", json!({}))
}

#[tauri::command]
pub fn vacuum_database(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "vacuum_database", json!({}))
}

#[tauri::command]
pub fn create_backup(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "create_backup", json!({}))
}

#[tauri::command]
pub fn list_backups(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_backups", json!({}))
}

#[tauri::command]
pub fn restore_backup(state: State<AppPaths>, backup_path: String) -> Result<Value, String> {
    run(&state, "restore_backup", json!({ "backup_path": backup_path }))
}

// ---------------------------------------------------------------------
// Health Center (Part 14)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn run_health_check(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "run_health_check", json!({}))
}

#[tauri::command]
pub fn get_health_score(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_health_score", json!({}))
}

#[tauri::command]
pub fn list_health_history(state: State<AppPaths>, limit: Option<i64>) -> Result<Value, String> {
    run(&state, "list_health_history", json!({ "limit": limit.unwrap_or(20) }))
}

#[tauri::command]
pub fn get_health_history_entry(state: State<AppPaths>, run_id: i64) -> Result<Value, String> {
    run(&state, "get_health_history_entry", json!({ "run_id": run_id }))
}

#[tauri::command]
pub fn log_health_repair(
    state: State<AppPaths>,
    check: String,
    action: String,
    media_id: Option<i64>,
) -> Result<Value, String> {
    run(&state, "log_health_repair", json!({ "check": check, "action": action, "media_id": media_id }))
}

#[tauri::command]
pub fn get_maintenance_profile(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_maintenance_profile", json!({}))
}

#[tauri::command]
pub fn set_maintenance_profile(state: State<AppPaths>, profile: String) -> Result<Value, String> {
    run(&state, "set_maintenance_profile", json!({ "profile": profile }))
}

#[tauri::command]
pub fn set_health_check_schedule(state: State<AppPaths>, schedule: String) -> Result<Value, String> {
    run(&state, "set_health_check_schedule", json!({ "schedule": schedule }))
}

#[tauri::command]
pub fn validate_backup(state: State<AppPaths>, backup_path: String) -> Result<Value, String> {
    run(&state, "validate_backup", json!({ "backup_path": backup_path }))
}

#[tauri::command]
pub fn export_health_report(state: State<AppPaths>, format: Option<String>) -> Result<Value, String> {
    run(
        &state,
        "export_health_report",
        json!({ "format": format.unwrap_or_else(|| "markdown".to_string()) }),
    )
}

// ---------------------------------------------------------------------
// Plugin SDK & Extension System (Part 15)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn install_plugin(state: State<AppPaths>, manifest: Value) -> Result<Value, String> {
    run(&state, "install_plugin", json!({ "manifest": manifest }))
}

#[tauri::command]
pub fn get_plugin(state: State<AppPaths>, plugin_id: String) -> Result<Value, String> {
    run(&state, "get_plugin", json!({ "plugin_id": plugin_id }))
}

#[tauri::command]
pub fn list_plugins(state: State<AppPaths>, state_filter: Option<String>) -> Result<Value, String> {
    run(&state, "list_plugins", json!({ "state": state_filter }))
}

#[tauri::command]
pub fn enable_plugin(state: State<AppPaths>, plugin_id: String) -> Result<Value, String> {
    run(&state, "enable_plugin", json!({ "plugin_id": plugin_id }))
}

#[tauri::command]
pub fn disable_plugin(state: State<AppPaths>, plugin_id: String, reason: Option<String>) -> Result<Value, String> {
    run(&state, "disable_plugin", json!({ "plugin_id": plugin_id, "reason": reason }))
}

#[tauri::command]
pub fn update_plugin(state: State<AppPaths>, plugin_id: String, manifest: Value) -> Result<Value, String> {
    run(&state, "update_plugin", json!({ "plugin_id": plugin_id, "manifest": manifest }))
}

#[tauri::command]
pub fn reload_plugin(state: State<AppPaths>, plugin_id: String) -> Result<Value, String> {
    run(&state, "reload_plugin", json!({ "plugin_id": plugin_id }))
}

#[tauri::command]
pub fn remove_plugin(state: State<AppPaths>, plugin_id: String, keep_data: Option<bool>) -> Result<Value, String> {
    run(
        &state,
        "remove_plugin",
        json!({ "plugin_id": plugin_id, "keep_data": keep_data.unwrap_or(true) }),
    )
}

#[tauri::command]
pub fn grant_plugin_permission(state: State<AppPaths>, plugin_id: String, permission: String) -> Result<Value, String> {
    run(
        &state,
        "grant_plugin_permission",
        json!({ "plugin_id": plugin_id, "permission": permission }),
    )
}

#[tauri::command]
pub fn revoke_plugin_permission(state: State<AppPaths>, plugin_id: String, permission: String) -> Result<Value, String> {
    run(
        &state,
        "revoke_plugin_permission",
        json!({ "plugin_id": plugin_id, "permission": permission }),
    )
}

#[tauri::command]
pub fn list_plugin_permissions(state: State<AppPaths>, plugin_id: String) -> Result<Value, String> {
    run(&state, "list_plugin_permissions", json!({ "plugin_id": plugin_id }))
}

#[tauri::command]
pub fn set_plugin_data(state: State<AppPaths>, plugin_id: String, key: String, value: Option<String>) -> Result<Value, String> {
    run(
        &state,
        "set_plugin_data",
        json!({ "plugin_id": plugin_id, "key": key, "value": value }),
    )
}

#[tauri::command]
pub fn get_plugin_data(state: State<AppPaths>, plugin_id: String, key: String) -> Result<Value, String> {
    run(&state, "get_plugin_data", json!({ "plugin_id": plugin_id, "key": key }))
}

#[tauri::command]
pub fn list_plugin_data(state: State<AppPaths>, plugin_id: String) -> Result<Value, String> {
    run(&state, "list_plugin_data", json!({ "plugin_id": plugin_id }))
}

#[tauri::command]
pub fn register_plugin_capability(
    state: State<AppPaths>,
    plugin_id: String,
    capability_type: String,
    capability_key: String,
    config: Option<Value>,
) -> Result<Value, String> {
    run(
        &state,
        "register_plugin_capability",
        json!({
            "plugin_id": plugin_id,
            "capability_type": capability_type,
            "capability_key": capability_key,
            "config": config,
        }),
    )
}

#[tauri::command]
pub fn unregister_plugin_capability(
    state: State<AppPaths>,
    plugin_id: String,
    capability_type: String,
    capability_key: String,
) -> Result<Value, String> {
    run(
        &state,
        "unregister_plugin_capability",
        json!({ "plugin_id": plugin_id, "capability_type": capability_type, "capability_key": capability_key }),
    )
}

#[tauri::command]
pub fn list_plugin_capabilities(
    state: State<AppPaths>,
    capability_type: Option<String>,
    plugin_id: Option<String>,
    enabled_only: Option<bool>,
) -> Result<Value, String> {
    run(
        &state,
        "list_plugin_capabilities",
        json!({
            "capability_type": capability_type,
            "plugin_id": plugin_id,
            "enabled_only": enabled_only.unwrap_or(true),
        }),
    )
}

#[tauri::command]
pub fn list_plugin_commands(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_plugin_commands", json!({}))
}

// Part 15: PLUGIN RUNTIME — a person invoking one of a plugin's own
// Command Palette entries (registered via register_plugin_capability
// above, capability_type "command_palette_command"). Runs the
// plugin's own code through `plugins/runtime.py::run_plugin` — see
// that module for the full security model.
#[tauri::command]
pub fn run_plugin_command(
    state: State<AppPaths>,
    plugin_id: String,
    capability_key: String,
    payload: Option<Value>,
) -> Result<Value, String> {
    run(
        &state,
        "run_plugin_command",
        json!({ "plugin_id": plugin_id, "capability_key": capability_key, "payload": payload.unwrap_or(json!({})) }),
    )
}

#[tauri::command]
pub fn subscribe_plugin_event(state: State<AppPaths>, plugin_id: String, event_name: String) -> Result<Value, String> {
    run(
        &state,
        "subscribe_plugin_event",
        json!({ "plugin_id": plugin_id, "event_name": event_name }),
    )
}

#[tauri::command]
pub fn unsubscribe_plugin_event(state: State<AppPaths>, plugin_id: String, event_name: String) -> Result<Value, String> {
    run(
        &state,
        "unsubscribe_plugin_event",
        json!({ "plugin_id": plugin_id, "event_name": event_name }),
    )
}

#[tauri::command]
pub fn list_plugin_event_subscriptions(state: State<AppPaths>, plugin_id: String) -> Result<Value, String> {
    run(&state, "list_plugin_event_subscriptions", json!({ "plugin_id": plugin_id }))
}

#[tauri::command]
pub fn list_plugin_event_log(state: State<AppPaths>, plugin_id: String, limit: Option<i64>) -> Result<Value, String> {
    run(
        &state,
        "list_plugin_event_log",
        json!({ "plugin_id": plugin_id, "limit": limit.unwrap_or(50) }),
    )
}

#[tauri::command]
pub fn log_plugin_error(state: State<AppPaths>, plugin_id: String, message: String, context: Option<Value>) -> Result<Value, String> {
    run(
        &state,
        "log_plugin_error",
        json!({ "plugin_id": plugin_id, "message": message, "context": context }),
    )
}

#[tauri::command]
pub fn list_plugin_errors(state: State<AppPaths>, plugin_id: String, limit: Option<i64>) -> Result<Value, String> {
    run(
        &state,
        "list_plugin_errors",
        json!({ "plugin_id": plugin_id, "limit": limit.unwrap_or(50) }),
    )
}

#[tauri::command]
pub fn clear_plugin_errors(state: State<AppPaths>, plugin_id: String) -> Result<Value, String> {
    run(&state, "clear_plugin_errors", json!({ "plugin_id": plugin_id }))
}

// ---------------------------------------------------------------------
// Portability: Import / Export / Archive (Part 15)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn build_export_package(
    state: State<AppPaths>,
    media_ids: Option<Vec<i64>>,
    collection_ids: Option<Vec<i64>>,
    automation_rule_ids: Option<Vec<i64>>,
    include: Option<Vec<String>>,
) -> Result<Value, String> {
    run(
        &state,
        "build_export_package",
        json!({
            "media_ids": media_ids,
            "collection_ids": collection_ids,
            "automation_rule_ids": automation_rule_ids,
            "include": include,
        }),
    )
}

#[tauri::command]
pub fn export_package_to_file(
    state: State<AppPaths>,
    destination_path: String,
    media_ids: Option<Vec<i64>>,
    collection_ids: Option<Vec<i64>>,
    automation_rule_ids: Option<Vec<i64>>,
    include: Option<Vec<String>>,
    compressed: Option<bool>,
) -> Result<Value, String> {
    run(
        &state,
        "export_package_to_file",
        json!({
            "destination_path": destination_path,
            "media_ids": media_ids,
            "collection_ids": collection_ids,
            "automation_rule_ids": automation_rule_ids,
            "include": include,
            "compressed": compressed.unwrap_or(true),
        }),
    )
}

#[tauri::command]
pub fn preview_import(state: State<AppPaths>, package_path: String, mode: Option<String>) -> Result<Value, String> {
    run(
        &state,
        "preview_import",
        json!({ "package_path": package_path, "mode": mode.unwrap_or_else(|| "merge".to_string()) }),
    )
}

#[tauri::command]
pub fn import_package(
    state: State<AppPaths>,
    package_path: String,
    mode: Option<String>,
    dry_run: Option<bool>,
) -> Result<Value, String> {
    run(
        &state,
        "import_package",
        json!({
            "package_path": package_path,
            "mode": mode.unwrap_or_else(|| "merge".to_string()),
            "dry_run": dry_run.unwrap_or(false),
        }),
    )
}

#[tauri::command]
pub fn list_portability_import_runs(state: State<AppPaths>, limit: Option<i64>) -> Result<Value, String> {
    run(&state, "list_portability_import_runs", json!({ "limit": limit.unwrap_or(20) }))
}

// ---------------------------------------------------------------------
// Migrating from other tools (Part 17: Letterboxd)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn preview_letterboxd_import(state: State<AppPaths>, export_path: String) -> Result<Value, String> {
    run(&state, "preview_letterboxd_import", json!({ "export_path": export_path }))
}

#[tauri::command]
pub fn import_letterboxd(state: State<AppPaths>, export_path: String) -> Result<Value, String> {
    run(&state, "import_letterboxd", json!({ "export_path": export_path }))
}

#[tauri::command]
pub fn export_archive(
    state: State<AppPaths>,
    destination_dir: String,
    media_ids: Option<Vec<i64>>,
) -> Result<Value, String> {
    run(
        &state,
        "export_archive",
        json!({ "destination_dir": destination_dir, "media_ids": media_ids }),
    )
}

// ---------------------------------------------------------------------
// Log Viewer (Part 16)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn list_logs(
    state: State<AppPaths>,
    level: Option<Vec<String>>,
    component: Option<String>,
    search: Option<String>,
    limit: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "list_logs",
        json!({ "level": level, "component": component, "search": search, "limit": limit.unwrap_or(200) }),
    )
}

#[tauri::command]
pub fn list_log_components(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_log_components", json!({}))
}

#[tauri::command]
pub fn clear_logs(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "clear_logs", json!({}))
}

#[tauri::command]
pub fn export_logs(
    state: State<AppPaths>,
    format: Option<String>,
    level: Option<Vec<String>>,
    limit: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "export_logs",
        json!({
            "format": format.unwrap_or_else(|| "markdown".to_string()),
            "level": level,
            "limit": limit.unwrap_or(500),
        }),
    )
}

// ---------------------------------------------------------------------
// Safe Mode & configuration recovery (Part 16)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn get_safe_mode_status(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_safe_mode_status", json!({}))
}

#[tauri::command]
pub fn enable_safe_mode(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "enable_safe_mode", json!({}))
}

#[tauri::command]
pub fn disable_safe_mode(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "disable_safe_mode", json!({}))
}

#[tauri::command]
pub fn reset_configuration(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "reset_configuration", json!({}))
}

#[tauri::command]
pub fn reset_theme(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "reset_theme", json!({}))
}

// ---------------------------------------------------------------------
// Diagnostics Center (Part 16)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn validate_database(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "validate_database", json!({}))
}

#[tauri::command]
pub fn validate_search_index(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "validate_search_index", json!({}))
}

#[tauri::command]
pub fn validate_plugins(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "validate_plugins", json!({}))
}

#[tauri::command]
pub fn validate_themes(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "validate_themes", json!({}))
}

#[tauri::command]
pub fn validate_workspaces(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "validate_workspaces", json!({}))
}

#[tauri::command]
pub fn validate_automation(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "validate_automation", json!({}))
}

#[tauri::command]
pub fn validate_health(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "validate_health", json!({}))
}

#[tauri::command]
pub fn run_diagnostics(state: State<AppPaths>, checks: Option<Vec<String>>) -> Result<Value, String> {
    run(&state, "run_diagnostics", json!({ "checks": checks }))
}

// ---------------------------------------------------------------------
// Simulation Mode (Part 16)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn simulate_export(state: State<AppPaths>, media_ids: Option<Vec<i64>>) -> Result<Value, String> {
    run(&state, "simulate_export", json!({ "media_ids": media_ids }))
}

#[tauri::command]
pub fn simulate_import(state: State<AppPaths>, package_path: String, mode: Option<String>) -> Result<Value, String> {
    run(
        &state,
        "simulate_import",
        json!({ "package_path": package_path, "mode": mode.unwrap_or_else(|| "merge".to_string()) }),
    )
}

#[tauri::command]
pub fn simulate_automation_rule(state: State<AppPaths>, rule_id: i64, media_id: i64) -> Result<Value, String> {
    run(&state, "simulate_automation_rule", json!({ "rule_id": rule_id, "media_id": media_id }))
}

#[tauri::command]
pub fn preview_repair_broken_references(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "preview_repair_broken_references", json!({}))
}

// ---------------------------------------------------------------------
// Benchmarks (Part 16)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn benchmark_search(state: State<AppPaths>, query: Option<String>, iterations: Option<i64>) -> Result<Value, String> {
    run(
        &state,
        "benchmark_search",
        json!({ "query": query.unwrap_or_else(|| "the".to_string()), "iterations": iterations.unwrap_or(20) }),
    )
}

#[tauri::command]
pub fn benchmark_database(state: State<AppPaths>, iterations: Option<i64>) -> Result<Value, String> {
    run(&state, "benchmark_database", json!({ "iterations": iterations.unwrap_or(20) }))
}

#[tauri::command]
pub fn benchmark_thumbnail(state: State<AppPaths>, iterations: Option<i64>) -> Result<Value, String> {
    run(&state, "benchmark_thumbnail", json!({ "iterations": iterations.unwrap_or(5) }))
}

#[tauri::command]
pub fn benchmark_metadata(state: State<AppPaths>, iterations: Option<i64>) -> Result<Value, String> {
    run(&state, "benchmark_metadata", json!({ "iterations": iterations.unwrap_or(200) }))
}

#[tauri::command]
pub fn run_benchmarks(state: State<AppPaths>, include: Option<Vec<String>>) -> Result<Value, String> {
    run(&state, "run_benchmarks", json!({ "include": include }))
}

// ---------------------------------------------------------------------
// Diagnostic Snapshot (Part 16)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn generate_diagnostic_snapshot(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "generate_diagnostic_snapshot", json!({}))
}

#[tauri::command]
pub fn export_diagnostic_snapshot(state: State<AppPaths>, snapshot: Value, format: Option<String>) -> Result<Value, String> {
    run(
        &state,
        "export_diagnostic_snapshot",
        json!({ "snapshot": snapshot, "format": format.unwrap_or_else(|| "json".to_string()) }),
    )
}

// ---------------------------------------------------------------------
// Recovery Center (Part 16)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn list_recovery_history(state: State<AppPaths>, limit: Option<i64>) -> Result<Value, String> {
    run(&state, "list_recovery_history", json!({ "limit": limit.unwrap_or(50) }))
}

#[tauri::command]
pub fn run_repair(state: State<AppPaths>, repair_name: String, subfolder: Option<String>) -> Result<Value, String> {
    run(&state, "run_repair", json!({ "repair_name": repair_name, "subfolder": subfolder }))
}

// ---------------------------------------------------------------------
// Compatibility, Migration & Long-Term Sustainability (Part 17)
// ---------------------------------------------------------------------

#[tauri::command]
pub fn get_version_info(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_version_info", json!({}))
}

#[tauri::command]
pub fn list_migration_history(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_migration_history", json!({}))
}

#[tauri::command]
pub fn preview_migration(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "preview_migration", json!({}))
}

#[tauri::command]
pub fn run_migration_with_backup(state: State<AppPaths>, create_backup_first: Option<bool>) -> Result<Value, String> {
    run(
        &state,
        "run_migration_with_backup",
        json!({ "create_backup_first": create_backup_first.unwrap_or(true) }),
    )
}

#[tauri::command]
pub fn list_migration_reports(state: State<AppPaths>, limit: Option<i64>) -> Result<Value, String> {
    run(&state, "list_migration_reports", json!({ "limit": limit.unwrap_or(20) }))
}

#[tauri::command]
pub fn explain_rollback(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "explain_rollback", json!({}))
}

#[tauri::command]
pub fn check_plugin_compatibility(state: State<AppPaths>, manifest: Value) -> Result<Value, String> {
    run(&state, "check_plugin_compatibility", json!({ "manifest": manifest }))
}

#[tauri::command]
pub fn list_deprecated_settings_in_use(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_deprecated_settings_in_use", json!({}))
}

#[tauri::command]
pub fn list_known_media_types(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_known_media_types", json!({}))
}

#[tauri::command]
pub fn semantic_search(
    state: State<AppPaths>,
    query: String,
    limit: Option<i64>,
    offset: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "semantic_search",
        json!({
            "query": query,
            "limit": limit.unwrap_or(25),
            "offset": offset.unwrap_or(0),
        }),
    )
}

#[tauri::command]
pub fn find_related_media(
    state: State<AppPaths>,
    media_id: i64,
    limit: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "find_related_media",
        json!({
            "media_id": media_id,
            "limit": limit.unwrap_or(8),
        }),
    )
}

#[tauri::command]
pub fn get_watch_config(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_watch_config", json!({}))
}

#[tauri::command]
pub fn set_watch_config(
    state: State<AppPaths>,
    enabled: bool,
    interval_minutes: Option<i64>,
) -> Result<Value, String> {
    run(
        &state,
        "set_watch_config",
        json!({
            "enabled": enabled,
            "interval_minutes": interval_minutes.unwrap_or(15),
        }),
    )
}

#[tauri::command]
pub fn sync_watched_folders(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "sync_watched_folders", json!({}))
}

#[tauri::command]
pub fn enrich_media_metadata(
    state: State<AppPaths>,
    media_id: i64,
    source: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "enrich_media_metadata",
        json!({
            "media_id": media_id,
            "source": source.unwrap_or_else(|| "local".to_string()),
        }),
    )
}

#[tauri::command]
pub fn export_encrypted_snapshot(
    state: State<AppPaths>,
    passphrase: String,
    target_path: Option<String>,
) -> Result<Value, String> {
    run(
        &state,
        "export_encrypted_snapshot",
        json!({
            "passphrase": passphrase,
            "target_path": target_path,
        }),
    )
}

#[tauri::command]
pub fn list_encrypted_snapshots(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "list_encrypted_snapshots", json!({}))
}

#[tauri::command]
pub fn restore_encrypted_snapshot(
    state: State<AppPaths>,
    source_path: String,
    passphrase: String,
) -> Result<Value, String> {
    run(
        &state,
        "restore_encrypted_snapshot",
        json!({
            "source_path": source_path,
            "passphrase": passphrase,
        }),
    )
}

#[tauri::command]
pub fn get_home_snapshot(state: State<AppPaths>) -> Result<Value, String> {
    run(&state, "get_home_snapshot", json!({}))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn autostart_flags_emit_string_booleans_and_clear_partner() {
        let flags = build_autostart_flags(
            crate::startup_behavior::KEY_RUN_AT_START_IN_TRAY,
            "true",
        );
        assert_eq!(flags["run_at_start"], json!("false"));
        assert_eq!(flags["run_at_start_in_tray"], json!("true"));
        assert_eq!(
            exclusive_autostart_partner(crate::startup_behavior::KEY_RUN_AT_START_IN_TRAY),
            crate::startup_behavior::KEY_RUN_AT_START
        );
    }

    #[test]
    fn update_automation_rule_normalizes_camel_case_fields() {
        let payload = normalize_automation_update_payload(
            42,
            json!({
                "name": "Night Watch",
                "groupName": "Archive",
                "sortOrder": 3,
                "triggerConfig": { "interval_hours": 24 },
                "enabled": true
            }),
        );
        assert_eq!(payload["rule_id"], json!(42));
        assert_eq!(payload["name"], json!("Night Watch"));
        assert_eq!(payload["group_name"], json!("Archive"));
        assert_eq!(payload["sort_order"], json!(3));
        assert_eq!(payload["trigger_config"], json!({ "interval_hours": 24 }));
        assert_eq!(payload["enabled"], json!(true));
        assert!(payload.get("groupName").is_none());
        assert!(payload.get("sortOrder").is_none());
        assert!(payload.get("triggerConfig").is_none());
    }
}
