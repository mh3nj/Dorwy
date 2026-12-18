//! The bridge between Tauri's Rust shell and the Python engine.
//!
//! Uses a persistent JSON-RPC-over-NDJSON worker (`python -m dorwy.cli --worker`)
//! so Python and SQLite stay warm across IPC commands instead of paying cold-start
//! overhead on every click. Automatically respawns on worker exit and falls back to
//! single-shot invocation if a custom interpreter wrapper rejects `--worker`.

use serde_json::Value;
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Mutex, OnceLock};

struct PersistentWorker {
    backend_dir: PathBuf,
    child: Child,
    stdin: ChildStdin,
    stdout: BufReader<ChildStdout>,
}

static WORKER: OnceLock<Mutex<Option<PersistentWorker>>> = OnceLock::new();
static NEXT_ID: AtomicU64 = AtomicU64::new(1);

fn worker_slot() -> &'static Mutex<Option<PersistentWorker>> {
    WORKER.get_or_init(|| Mutex::new(None))
}

pub fn call_python(
    backend_dir: &Path,
    command: &str,
    args: Value,
    db_path: &str,
) -> Result<Value, String> {
    if let Ok(result) = call_via_persistent_worker(backend_dir, command, &args, db_path) {
        return result;
    }

    // Fallback to single-shot invocation (e.g., if worker respawn fails or a test wrapper rejects --worker).
    call_python_oneshot(backend_dir, command, args, db_path)
}

fn call_via_persistent_worker(
    backend_dir: &Path,
    command: &str,
    args: &Value,
    db_path: &str,
) -> Result<Result<Value, String>, String> {
    let mut guard = worker_slot()
        .lock()
        .map_err(|_| "python worker lock poisoned".to_string())?;

    for attempt in 0..2 {
        let needs_spawn = match guard.as_ref() {
            Some(w) => w.backend_dir != backend_dir,
            None => true,
        };
        if needs_spawn {
            *guard = None;
            *guard = Some(spawn_worker(backend_dir)?);
        }

        let id = NEXT_ID.fetch_add(1, Ordering::Relaxed);
        let request = serde_json::json!({
            "id": id,
            "command": command,
            "args": args,
            "db_path": db_path,
        });

        let worker = guard.as_mut().expect("worker initialized above");
        let write_res = writeln!(worker.stdin, "{request}").and_then(|_| worker.stdin.flush());
        if write_res.is_err() {
            let _ = worker.child.kill();
            *guard = None;
            if attempt == 0 {
                continue;
            }
            return Err("failed to write request to persistent python worker".to_string());
        }

        let mut line = String::new();
        match worker.stdout.read_line(&mut line) {
            Ok(0) | Err(_) => {
                let _ = worker.child.kill();
                *guard = None;
                if attempt == 0 {
                    continue;
                }
                return Err("persistent python worker closed unexpectedly".to_string());
            }
            Ok(_) => return Ok(parse_response_line(&line)),
        }
    }

    Err("persistent python worker unavailable".to_string())
}

fn spawn_worker(backend_dir: &Path) -> Result<PersistentWorker, String> {
    let mut last_error: Option<String> = None;
    for candidate in python_candidates() {
        let mut cmd = Command::new(&candidate);
        let mut args = python_args();
        args.push("--worker".to_string());
        cmd.args(&args)
            .current_dir(backend_dir)
            .env("PYTHONUNBUFFERED", "1")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());

        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }

        match cmd.spawn() {
            Ok(mut child) => {
                let stdin = child
                    .stdin
                    .take()
                    .ok_or_else(|| "failed to open stdin for persistent python worker".to_string())?;
                let stdout = child
                    .stdout
                    .take()
                    .ok_or_else(|| "failed to open stdout for persistent python worker".to_string())?;
                return Ok(PersistentWorker {
                    backend_dir: backend_dir.to_path_buf(),
                    child,
                    stdin,
                    stdout: BufReader::new(stdout),
                });
            }
            Err(err) => {
                last_error = Some(format!(
                    "failed to spawn persistent python worker '{candidate}': {err}"
                ));
            }
        }
    }
    Err(last_error.unwrap_or_else(|| "no python interpreter candidate to try".to_string()))
}

fn call_python_oneshot(
    backend_dir: &Path,
    command: &str,
    args: Value,
    db_path: &str,
) -> Result<Value, String> {
    let payload = serde_json::json!({
        "command": command,
        "args": args,
        "db_path": db_path,
    });

    let mut last_spawn_error: Option<String> = None;
    for candidate in python_candidates() {
        match try_call_python(&candidate, backend_dir, &payload) {
            Ok(response) => return Ok(response),
            Err(CallError::Spawn(e)) => {
                last_spawn_error = Some(e);
            }
            Err(CallError::Other(e)) => return Err(e),
        }
    }
    Err(last_spawn_error.unwrap_or_else(|| "no python interpreter candidate to try".to_string()))
}

enum CallError {
    Spawn(String),
    Other(String),
}

fn try_call_python(python_executable: &str, backend_dir: &Path, payload: &Value) -> Result<Value, CallError> {
    let mut command = Command::new(python_executable);
    command
        .args(python_args())
        .current_dir(backend_dir)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }

    let mut child = command.spawn().map_err(|e| {
        CallError::Spawn(format!(
            "failed to start the Dorwy python backend (looked for '{python_executable}' on PATH): {e}"
        ))
    })?;

    child
        .stdin
        .as_mut()
        .ok_or_else(|| CallError::Other("failed to open stdin for python backend".to_string()))?
        .write_all(payload.to_string().as_bytes())
        .map_err(|e| CallError::Other(format!("failed to write request to python backend: {e}")))?;

    let output = child
        .wait_with_output()
        .map_err(|e| CallError::Other(format!("failed to read python backend output: {e}")))?;

    let stdout = String::from_utf8_lossy(&output.stdout);
    let last_line = stdout.lines().last().unwrap_or_default();

    if last_line.is_empty() {
        return Err(CallError::Other(format!(
            "python backend produced no output (exit code {:?}). stderr: {}",
            output.status.code(),
            String::from_utf8_lossy(&output.stderr)
        )));
    }

    parse_response_line(last_line).map_err(CallError::Other)
}

pub(crate) fn parse_response_line(line: &str) -> Result<Value, String> {
    let trimmed = line.trim();
    if trimmed.is_empty() {
        return Err("python backend returned an empty response line".to_string());
    }

    let response: Value = serde_json::from_str(trimmed)
        .map_err(|e| format!("invalid JSON from python backend: {e} (raw: {trimmed})"))?;

    match response.get("ok").and_then(Value::as_bool) {
        Some(true) => Ok(response.get("data").cloned().unwrap_or(Value::Null)),
        _ => {
            let message = response
                .get("error")
                .and_then(Value::as_str)
                .unwrap_or("unknown error from python backend");
            Err(message.to_string())
        }
    }
}

fn python_candidates() -> Vec<String> {
    if let Ok(custom) = std::env::var("DORWY_PYTHON") {
        return vec![custom];
    }
    if !cfg!(debug_assertions) {
        return vec![bundled_python_exe().to_string_lossy().into_owned()];
    }
    if cfg!(windows) {
        vec!["python".to_string(), "py".to_string(), "python3".to_string()]
    } else {
        vec!["python3".to_string(), "python".to_string()]
    }
}

fn python_args() -> Vec<String> {
    if cfg!(debug_assertions) || std::env::var("DORWY_PYTHON").is_ok() {
        vec!["-m".to_string(), "dorwy.cli".to_string()]
    } else {
        let script = std::env::var("DORWY_RESOURCE_DIR")
            .map(|dir| PathBuf::from(dir).join("python").join("dorwy_cli.py"))
            .unwrap_or_else(|_| PathBuf::from("dorwy_cli.py"));
        vec![script.to_string_lossy().into_owned()]
    }
}

fn bundled_python_exe() -> PathBuf {
    let resource_dir = std::env::var("DORWY_RESOURCE_DIR").unwrap_or_default();
    if cfg!(windows) {
        PathBuf::from(resource_dir).join("python").join("python.exe")
    } else {
        PathBuf::from(resource_dir).join("python").join("bin").join("python3")
    }
}

#[cfg(test)]
mod tests {
    use super::parse_response_line;
    use serde_json::json;

    #[test]
    fn parse_response_line_extracts_data_on_success() {
        let parsed = parse_response_line(r#"{"id":7,"ok":true,"data":{"count":3}}"#).unwrap();
        assert_eq!(parsed, json!({"count": 3}));
    }

    #[test]
    fn parse_response_line_propagates_backend_error() {
        let err = parse_response_line(r#"{"id":2,"ok":false,"error":"db locked"}"#).unwrap_err();
        assert_eq!(err, "db locked");
    }

    #[test]
    fn parse_response_line_rejects_empty_and_invalid_json() {
        assert!(parse_response_line("   \n").is_err());
        assert!(parse_response_line("not-json").is_err());
    }
}
