//! Startup & tray behavior: the Settings → General checkboxes live in
//! the library's settings table (written by the frontend through the
//! normal set_setting command), and this module applies them:
//!
//! - `run_at_start` / `run_at_start_in_tray` are mutually exclusive —
//!   the frontend enforces it, and apply_autostart re-derives the
//!   registry entry from whichever flag is set, so they can never
//!   disagree with what the user last picked.
//! - Windows autostart is the standard HKCU Run key (per-user, no
//!   admin rights needed). The registry entry carries the
//!   `--dorwy-tray` argument when tray-start is selected; main.rs
//!   hides the window when it sees that flag. reg.exe requires the
//!   full key name INCLUDING the `HKCU\` hive prefix — a bare
//!   `Software\...` path is rejected with "Invalid key name", which
//!   silently disabled the whole feature once (the failure only
//!   surfaced as an error bubble in Settings → General).
//! - close_to_tray is read live by the window-close handler, so
//!   toggling it takes effect immediately without a restart.
//!
//! Failures are returned as strings (shown in the UI) rather than
//! panicking — a missing registry key must never take the app down.

use serde_json::Value;

/// The settings-table keys these checkboxes persist under.
pub const KEY_RUN_AT_START: &str = "run_at_start";
pub const KEY_RUN_AT_START_IN_TRAY: &str = "run_at_start_in_tray";
pub const KEY_CLOSE_TO_TRAY: &str = "close_to_tray";

const RUN_KEY: &str = "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run";
const RUN_VALUE_NAME: &str = "Dorwy";

/// Reconcile the HKCU Run key with the two autostart flags. `flags` is
/// the settings row straight from the backend (string "true"/"false"
/// values, same as everywhere else in the settings table).
pub fn apply_autostart(current_exe: &str, flags: &Value) -> Result<(), String> {
    apply_autostart_flags(
        current_exe,
        flag(flags, KEY_RUN_AT_START),
        flag(flags, KEY_RUN_AT_START_IN_TRAY),
    )
}

/// Same decision as [`apply_autostart`], for callers that already hold
/// the flags as bools (main.rs reads them from the startup settings
/// before the webview exists).
pub fn apply_autostart_flags(
    current_exe: &str,
    run_at_start: bool,
    start_in_tray: bool,
) -> Result<(), String> {
    if !(run_at_start || start_in_tray) {
        remove_autostart()
    } else {
        let launch = build_autostart_command(current_exe, start_in_tray);
        set_run_value(&launch)
    }
}

pub fn build_autostart_command(current_exe: &str, start_in_tray: bool) -> String {
    let mut launch = format!("\"{}\"", current_exe);
    if start_in_tray {
        // The quoted exe plus the flag: main.rs hides the window
        // when launched with --dorwy-tray.
        launch.push_str(" --dorwy-tray");
    }
    launch
}

pub fn flag(flags: &Value, key: &str) -> bool {
    match flags.get(key) {
        Some(Value::String(s)) => s == "true",
        Some(Value::Bool(b)) => *b,
        _ => false,
    }
}

fn is_reg_missing_error(err: &str) -> bool {
    err.to_lowercase().contains("unable to find")
}

fn set_run_value(launch_command: &str) -> Result<(), String> {
    set_run_value_named(RUN_VALUE_NAME, launch_command)
}

#[cfg(windows)]
fn set_run_value_named(value_name: &str, launch_command: &str) -> Result<(), String> {
    reg(
        &[
            "add",
            RUN_KEY,
            "/v",
            value_name,
            "/t",
            "REG_SZ",
            "/d",
            launch_command,
            "/f",
        ],
        "register the Windows startup entry",
    )
}

#[cfg(not(windows))]
fn set_run_value_named(_value_name: &str, _launch_command: &str) -> Result<(), String> {
    // HKCU Run registry entries only apply on Windows. Non-Windows builds
    // persist the preference cleanly without failing compilation or startup.
    Ok(())
}

fn remove_autostart() -> Result<(), String> {
    remove_named(RUN_VALUE_NAME)
}

#[cfg(windows)]
fn remove_named(value_name: &str) -> Result<(), String> {
    // Deleting a value that doesn't exist is fine — that's already the
    // state we want. reg.exe exits 1 with an "unable to find" message
    // in that case; match it case-insensitively, because the message's
    // capitalization differs between Windows builds.
    let result = reg(
        &["delete", RUN_KEY, "/v", value_name, "/f"],
        "remove the Windows startup entry",
    );
    match result {
        Ok(()) => Ok(()),
        Err(err) if is_reg_missing_error(&err) => Ok(()),
        Err(err) => Err(err),
    }
}

#[cfg(not(windows))]
fn remove_named(_value_name: &str) -> Result<(), String> {
    Ok(())
}

#[cfg(windows)]
fn reg(args: &[&str], what: &str) -> Result<(), String> {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;

    let output = std::process::Command::new("reg")
        .args(args)
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map_err(|e| format!("failed to run reg.exe to {what}: {e}"))?;

    if output.status.success() {
        return Ok(());
    }
    let stderr = String::from_utf8_lossy(&output.stderr);
    Err(format!("reg.exe failed to {what}: {}", stderr.trim()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn flag_accepts_both_string_and_bool_values() {
        let flags = json!({
            "run_at_start": "true",
            "run_at_start_in_tray": false,
            "close_to_tray": true,
            "other": "false"
        });
        assert!(flag(&flags, "run_at_start"));
        assert!(!flag(&flags, "run_at_start_in_tray"));
        assert!(flag(&flags, "close_to_tray"));
        assert!(!flag(&flags, "other"));
        assert!(!flag(&flags, "missing"));
    }

    #[test]
    fn build_autostart_command_appends_tray_flag_only_when_requested() {
        assert_eq!(
            build_autostart_command("C:\\Program Files\\Dorwy\\dorwy.exe", false),
            "\"C:\\Program Files\\Dorwy\\dorwy.exe\""
        );
        assert_eq!(
            build_autostart_command("C:\\Program Files\\Dorwy\\dorwy.exe", true),
            "\"C:\\Program Files\\Dorwy\\dorwy.exe\" --dorwy-tray"
        );
    }

    #[test]
    fn missing_reg_error_detection_is_case_insensitive() {
        assert!(is_reg_missing_error(
            "ERROR: The system was unable to find the specified registry key or value."
        ));
        assert!(is_reg_missing_error("UNABLE TO FIND value"));
        assert!(!is_reg_missing_error("Access is denied."));
    }
}
