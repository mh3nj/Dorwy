"""Cross-checks that every command is wired consistently across all four
layers: backend/dorwy/cli.py <-> src-tauri/src/commands.rs <->
src-tauri/src/main.rs <-> src/lib/tauri.ts.

Run with: python3 scripts/check_command_wiring.py

This is what backs the "every command is cross-checked by a script, not
by eye" claim in README.md/docs/ARCHITECTURE.md. It doesn't run/compile
anything (no Rust toolchain assumed), it's a static, regex-based
consistency check, cheap enough to run after every new part.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

cli_src = (ROOT / "backend/dorwy/cli.py").read_text()
static_keys = set(re.findall(r'^\s*"([a-z0-9_]+)":\s*[\w.]+', cli_src, re.MULTILINE))
dynamic_keys = set(re.findall(r'commands\["([a-z0-9_]+)"\]\s*=', cli_src))
python_commands = static_keys | dynamic_keys

rust_src = (ROOT / "src-tauri/src/commands.rs").read_text()
rust_fn_blocks = re.findall(
    r'#\[tauri::command\]\s*\npub fn (\w+)\([^)]*\)[^{]*\{(.*?)\n\}',
    rust_src, re.DOTALL
)
rust_fn_to_python_cmd = {}
for fn_name, body in rust_fn_blocks:
    m = re.search(r'run\(\s*&state,\s*"([a-z0-9_]+)"', body)
    rust_fn_to_python_cmd[fn_name] = m.group(1) if m else None

main_src = (ROOT / "src-tauri/src/main.rs").read_text()
registered = set(re.findall(r'commands::(\w+),', main_src))

ts_src = (ROOT / "src/lib/tauri.ts").read_text()
# Robust against multi-line generics: for each safeInvoke call site, take
# the first quoted string that follows it (that string is the command name
# regardless of how the generic parameter is formatted).
ts_commands = set()
for m in re.finditer(r'\bsafeInvoke\b', ts_src):
    rest = ts_src[m.end():m.end() + 400]
    s = re.search(r'"([a-z0-9_]+)"', rest)
    if s:
        ts_commands.add(s.group(1))

print(f"Python commands: {len(python_commands)} | Rust fns: {len(rust_fn_to_python_cmd)} | "
      f"main.rs registered: {len(registered)} | ts safeInvoke calls: {len(ts_commands)}")

errors = []
for fn_name, py_cmd in rust_fn_to_python_cmd.items():
    if py_cmd and py_cmd not in python_commands:
        errors.append(f"Rust fn `{fn_name}` -> python `{py_cmd}` NOT FOUND in cli.py")
for fn_name in rust_fn_to_python_cmd:
    if fn_name not in registered:
        errors.append(f"Rust fn `{fn_name}` not registered in main.rs")
for fn_name in registered:
    if fn_name not in rust_fn_to_python_cmd:
        errors.append(f"main.rs registers `{fn_name}` with no matching Rust fn")
# THE FIX: compare ts_commands against RUST FN NAMES (what invoke() actually dispatches on)
# Commands invoked only from within the Rust shell itself (startup,
# scheduler thread), never from the webview, so they legitimately have
# no tauri.ts caller.
RUST_ONLY_FNS = {"get_window_settings"}

missing_in_ts = set(rust_fn_to_python_cmd) - ts_commands - RUST_ONLY_FNS
for fn in sorted(missing_in_ts):
    errors.append(f"Rust fn `{fn}` has no tauri.ts safeInvoke(\"{fn}\", ...) caller")
extra_in_ts = ts_commands - set(rust_fn_to_python_cmd)
for fn in sorted(extra_in_ts):
    errors.append(f"tauri.ts calls invoke(\"{fn}\") but no such Rust command exists")

if errors:
    print(f"\n{len(errors)} problem(s):")
    for e in errors:
        print(" -", e)
else:
    print("\nAll good: cli.py <-> commands.rs <-> main.rs <-> tauri.ts (by Rust fn name) are fully consistent.")
