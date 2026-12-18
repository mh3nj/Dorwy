# Engineering Notes

Bugs that took real debugging, recorded so they do not get re-introduced. Each
entry lists the symptom, how it was diagnosed, and the fix that shipped.

## Verification tooling

- `scripts/check_command_wiring.py` compares frontend RPC call sites against
  the 329 Tauri command signatures.
- `scripts/check_i18n.mjs` audits the seven locale files for missing or
  mismatched keys.
- `backend/tests/` runs the Python service test suite: 59 modules, 799 tests.
- `cargo test` in `src-tauri/` covers the Rust shell.

## 1. Trash purge over-counted missing files

**Problem.** Purge counted every database row in the trash, not just rows whose
files still existed on disk. Users saw inflated counts and confirmations for
files that were already gone.

**Diagnosis.** Reproduced by deleting a trashed file out-of-band and re-running
the purge. The count came from the database row, not the filesystem.

**Fix.** Added an existence check per trashed file before counting. Rows whose
files are missing are counted separately and removed without touching disk.

## 2. Windows-only registry calls broke non-Windows builds

**Problem.** The Rust shell called Windows registry APIs unconditionally when
implementing autostart and startup registration. `cargo build` failed on macOS
and Linux with unresolved symbols.

**Diagnosis.** Cross-compiling and building on Linux reproduced the failure.
The offending calls were in the startup module.

**Fix.** Isolated all registry access behind `#[cfg(windows)]`. Added
cross-platform fallbacks: launch-agent plist registration on macOS and
`.desktop` autostart entries on Linux. Non-Windows builds compile and keep the
same tray and startup behavior.

## 3. `startup_behavior` and `set_window_setting` coercion drift

**Problem.** Two related settings drifted apart in two ways. The frontend sent
`"true"` as a string where the backend expected a boolean, so the value
round-tripped inconsistently. Separately, the tray "minimize to tray" and "close
to tray" flags are mutually exclusive, and toggling one did not clear the
other, leaving both set.

**Diagnosis.** Added targeted Rust unit tests around the settings handlers. The
tests exposed both the type mismatch and the missing partner-flag clear.

**Fix.** Enforced boolean coercion at the command boundary so `"true"` and
`true` are treated identically. Toggling either tray flag now atomically clears
its partner. Both behaviors are covered by unit tests.

## 4. `update_automation_rule` dropped camelCase payloads

**Problem.** Automation rules created from the UI would not update through
`update_automation_rule`. The frontend sent camelCase field names; the Rust
handler expected snake_case and silently dropped unknown keys.

**Diagnosis.** Logged the incoming payload on a failing update. The camelCase
keys were present in the JSON but absent from the deserialized struct.

**Fix.** Normalized the payload casing at the command boundary, matching the
convention used elsewhere in the bridge. Added a test that round-trips a
camelCase rule through the handler.