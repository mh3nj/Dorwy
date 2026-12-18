//! Window behavior settings read at startup, before the webview exists.
//!
//! The three Settings → General checkboxes ("Run at start", "Run at
//! start in tray", "Close to tray") are stored in the library's
//! `settings` table by the frontend. But *applying* them has to happen
//! before any webview code runs — the window must not flash open if
//! the user asked to start in the tray, and the close-to-tray handler
//! must be attached before the user can ever click close.
//!
//! Reading them here does NOT add a SQLite dependency to the Rust
//! shell (Cargo.toml's "small, easy-to-audit dependency set" note):
//! the Python bridge is already the app's one door into the database,
//! so startup walks through it — one synchronous `all_settings` call
//! before the window shows. Costs one short-lived subprocess per
//! launch; buys zero new Rust-side SQL code.
//!
//! Any failure (backend missing, first launch with no database yet,
//! unreadable output) degrades to the defaults — which is exactly the
//! pre-checkbox behavior: show the window, normal close, no
//! autostart. Startup settings must never prevent startup.

use serde::Deserialize;

#[derive(Debug, Clone, Copy, Default, Serialize, Deserialize)]
pub struct WindowSettings {
    pub run_at_start: bool,
    pub start_in_tray: bool,
    pub close_to_tray: bool,
}

// `Serialize` above needs this import in serde's derive expansion.
use serde::Serialize;

/// Read the window flags through the Python bridge (`all_settings` —
/// the same command the frontend uses; startup just calls it first).
pub fn read_window_settings(
    backend_dir: &std::path::Path,
    db_path: &str,
) -> WindowSettings {
    let response = crate::python_bridge::call_python(backend_dir, "all_settings", serde_json::json!({}), db_path);
    let Ok(value) = response else {
        return WindowSettings::default();
    };

    fn flag(value: &serde_json::Value, key: &str) -> bool {
        value.get(key).and_then(|v| v.as_str()) == Some("true")
    }

    WindowSettings {
        run_at_start: flag(&value, "run_at_start"),
        start_in_tray: flag(&value, "run_at_start_in_tray"),
        close_to_tray: flag(&value, "close_to_tray"),
    }
}
