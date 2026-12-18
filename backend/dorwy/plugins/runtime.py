"""Plugin Runtime (Part 15: PLUGIN SYSTEM's still-missing piece).

`plugins/service.py`'s own module docstring named exactly this gap:
"A future plugin runtime... is what would let
`list_capabilities(..., 'automation_action')` actually execute instead
of just being visible." This module is that — for a plugin that
declares an `entry_point` (migration 0013), `run_plugin` actually runs
its code, not just its declared metadata.

THE DESIGN, PLAINLY: subprocess-per-plugin, capability-mediated.

A plugin's own code is never handed a database connection, never
imported into this process, and never calls back into any Dorwy
function directly. It is spawned as its own subprocess
(`sys.executable <entry_point>`), given exactly one JSON object on
stdin, and expected to produce exactly one JSON object on stdout
before `RUNTIME_TIMEOUT_SECONDS` elapses. Everything the plugin wants
Dorwy to actually *do* — send a notification, add a timeline event,
remember something for next time — has to be named as an `action` in
that response, never performed directly. `run_plugin` is the only code
that touches the real database on the plugin's behalf, and it does so
through `_ACTIONS`: one dict entry per action type, each checking the
plugin's own declared `capabilities` and granted `permissions` (the
same two things `plugins/service.py::register_capability` already
gates on) before calling the real, trusted function underneath. A
plugin can propose anything in its response; only what its own
manifest already earned it actually happens.

This is why "plugins are data first, code second" (see
`plugins/service.py`'s module docstring) was never a limitation to
work around, only a foundation to build on: the manifest/capability/
permission system already existed, already validated, already
user-approved per permission — this runtime adds nothing to *that*
model, it just gives a plugin's own logic a way to participate in it.

WHAT THIS DOES NOT DO — stated plainly, not left implicit:

This is *API-level* sandboxing (a fixed, small set of callable
actions, each permission-checked) — not *OS-level* sandboxing. The
plugin subprocess is an ordinary Python process: no seccomp filter, no
container, no memory limit beyond what the OS itself enforces, and
`RUNTIME_TIMEOUT_SECONDS` bounds wall-clock time, not CPU or memory
use. A plugin's code can still read/write any file its OS-level
permissions allow, open network connections, or spawn its own child
processes — none of that is blocked, because doing so would need real
OS-level containment (a proper WASM host, or launching each plugin in
a genuinely restricted process/container), which is a substantial
subsystem of its own, not something this module's `subprocess.run`
call provides for free. What this module *does* guarantee is narrower
but real: a plugin's code, however it behaves, cannot reach Dorwy's
database except through the exact actions listed in `_ACTIONS`, each
gated by the same permission system a person already approved.
Treat an installed plugin the way you'd treat any other program you
chose to run on your machine — this runtime constrains what it can do
*to Dorwy specifically*, not what it can do in general.

THE PLUGIN'S OWN CONTRACT (what `entry_point`'s script must do):

    Read one JSON object from stdin:
        {
          "event": "media_imported",          # why this run happened
          "payload": {"media_id": 42, ...},    # event-specific data
          "capabilities": ["timeline_event"],  # this plugin's own declared capabilities
          "granted_permissions": ["create_timeline_events"],
          "plugin_data": {"run_count": "3"}    # this plugin's own stored key/value data
        }

    Write one JSON object to stdout before exiting:
        {
          "actions": [
            {"type": "create_timeline_event", "media_id": 42,
             "event_type": "my_plugin_note", "icon": "sparkles"},
            {"type": "set_plugin_data", "key": "run_count", "value": "4"}
          ],
          "log": "optional human-readable line, kept in plugin_event_log"
        }

    `actions` may be empty or omitted — a plugin that only wants to
    observe an event and do nothing is entirely valid. See
    `plugins/examples/hello-world/` for a complete, minimal, working
    example that actually runs under this contract.

WHY EVENTS AND COMMANDS SHARE ONE ENTRY POINT: a plugin invoked because
of a subscribed event (`event_name` is one of `manifest.EVENTS`, e.g.
`"media_imported"`) and a plugin invoked because a person ran one of
its Command Palette entries (`event_name` is `"command:<capability_key>"`)
go through the exact same `run_plugin` call — from the plugin script's
own point of view, both are just "a request came in on stdin, respond
on stdout." No special-casing needed on either side.
"""

from __future__ import annotations

import json
import subprocess
import sys
import sqlite3
from pathlib import Path

from dorwy.notifications.service import notify
from dorwy.plugins.service import get_plugin, list_plugin_data, log_plugin_error, set_plugin_data
from dorwy.settings.service import is_safe_mode_active
from dorwy.timeline.service import record_event

# Wall-clock only (see this module's own "what this does not do"
# section) — long enough for genuine work, short enough that one slow
# or hung plugin can't stall the CLI command it was dispatched from.
RUNTIME_TIMEOUT_SECONDS = 5

# Cap on stdout size: a plugin returning gigabytes of JSON is either
# broken or hostile, and json.loads on an unbounded string is itself a
# resource-exhaustion vector worth refusing before it's ever parsed.
MAX_RESPONSE_BYTES = 1_000_000


class PluginActionError(Exception):
    """Raised by an `_ACTIONS` handler for a request that's well-formed
    JSON but not actually allowed — an action the plugin's manifest
    never earned, or one missing a required field. Caught by
    `run_plugin` per-action, so one bad action in a response doesn't
    also discard the other, valid ones."""


def _action_create_notification(conn: sqlite3.Connection, plugin: dict, action: dict) -> dict:
    if "notification_provider" not in plugin["capabilities"]:
        raise PluginActionError("Plugin did not declare the 'notification_provider' capability.")
    if "create_notifications" not in plugin["permissions_granted"]:
        raise PluginActionError("Plugin has not been granted the 'create_notifications' permission.")
    title = action.get("title")
    if not title or not isinstance(title, str):
        raise PluginActionError("'create_notification' action needs a non-empty string 'title'.")
    notify(
        conn, "plugin_notifications", f"{plugin['name']}: {title}",
        body=action.get("body"), priority=action.get("priority", "normal"),
    )
    return {"type": "create_notification", "title": title}


def _action_create_timeline_event(conn: sqlite3.Connection, plugin: dict, action: dict) -> dict:
    if "timeline_event" not in plugin["capabilities"]:
        raise PluginActionError("Plugin did not declare the 'timeline_event' capability.")
    if "create_timeline_events" not in plugin["permissions_granted"]:
        raise PluginActionError("Plugin has not been granted the 'create_timeline_events' permission.")
    media_id = action.get("media_id")
    if not isinstance(media_id, int):
        raise PluginActionError("'create_timeline_event' action needs an integer 'media_id'.")
    if conn.execute("SELECT 1 FROM media WHERE id = ?", (media_id,)).fetchone() is None:
        raise PluginActionError(f"No such media item: {media_id}")
    # Namespaced with the plugin's own id, same reasoning as
    # `dispatch_plugin_event` logging per-plugin rows — a timeline
    # reader should always be able to tell which plugin left an entry.
    event_type = f"plugin:{plugin['id']}:{action.get('event_type') or 'note'}"
    with conn:
        record_event(conn, media_id, event_type, icon=action.get("icon"))
    return {"type": "create_timeline_event", "media_id": media_id}


def _action_set_plugin_data(conn: sqlite3.Connection, plugin: dict, action: dict) -> dict:
    # No capability/permission gate needed beyond "installed and
    # enabled": `set_plugin_data` is always scoped to the calling
    # plugin's own id (never one the action itself could name), so
    # this can only ever touch that plugin's own rows — the same
    # self-contained shape `plugins/service.py::set_plugin_data`
    # already had before this runtime existed.
    key = action.get("key")
    if not key or not isinstance(key, str):
        raise PluginActionError("'set_plugin_data' action needs a non-empty string 'key'.")
    value = action.get("value")
    if value is not None and not isinstance(value, str):
        raise PluginActionError("'set_plugin_data' action's 'value' must be a string or null.")
    set_plugin_data(conn, plugin["id"], key, value)
    return {"type": "set_plugin_data", "key": key}


# One entry per supported action type. Adding a new one — to cover
# another capability type — is exactly this: one more function, one
# more dict entry, matching Part 15's own "future capabilities should
# require no architectural redesign." What's covered today is
# deliberately the smallest set that proves the whole model end to
# end, not the full 19-capability surface `manifest.CAPABILITIES`
# lists — expanding it further is mechanical from here, not a redesign.
_ACTIONS = {
    "create_notification": _action_create_notification,
    "create_timeline_event": _action_create_timeline_event,
    "set_plugin_data": _action_set_plugin_data,
}


def _entry_point_path(plugin_dir: Path, entry_point: str) -> Path | None:
    """`manifest.py`'s `_ENTRY_POINT_RE` already refuses any
    `entry_point` containing a path separator at validation time, which
    makes escaping `plugin_dir` structurally impossible through this
    field alone — but a manifest reaching this point didn't necessarily
    pass through `validate_manifest` on this exact trip (a row edited
    directly, or a future code path that skips it), so this checks the
    resolved result actually stays inside `plugin_dir` anyway. Same
    "don't rely on a single check" discipline as
    `portability/service.py`'s `_resolve_within` for the same class of
    concern, in a different module because the domains are different
    enough not to share code, not because the reasoning is."""
    target = (plugin_dir / entry_point).resolve()
    plugin_dir_resolved = plugin_dir.resolve()
    if plugin_dir_resolved != target and plugin_dir_resolved not in target.parents:
        return None
    return target


def run_plugin(
    conn: sqlite3.Connection,
    plugins_dir: str | Path,
    plugin_id: str,
    event_name: str,
    payload: dict | None = None,
    timeout_seconds: float = RUNTIME_TIMEOUT_SECONDS,
) -> dict:
    """Actually run a plugin's code for one event or command invocation.
    See this module's own docstring for the full contract and security
    model. `timeout_seconds` defaults to `RUNTIME_TIMEOUT_SECONDS` for
    every real caller; it's a parameter (not just a module constant)
    so tests can exercise the timeout path in well under a second
    instead of actually waiting `RUNTIME_TIMEOUT_SECONDS` out. Never
    raises for a plugin's own misbehavior — a bad plugin produces a
    `{"ran": False, "reason": ...}` result and (via `log_plugin_error`)
    counts toward Part 15's existing auto-disable threshold, exactly
    like every other plugin failure path already did before this
    module existed."""
    if is_safe_mode_active(conn):
        return {"ran": False, "reason": "safe_mode_active"}

    plugin = get_plugin(conn, plugin_id)
    if plugin is None:
        raise ValueError(f"No such plugin: {plugin_id!r}")
    if plugin["state"] != "enabled":
        return {"ran": False, "reason": "not_enabled"}
    if not plugin.get("entry_point"):
        # Not an error — a purely declarative plugin (a theme, a
        # config-only health check) is still entirely valid and simply
        # has nothing for this runtime to execute.
        return {"ran": False, "reason": "no_entry_point"}

    plugin_dir = Path(plugins_dir) / plugin_id
    entry_path = _entry_point_path(plugin_dir, plugin["entry_point"])
    if entry_path is None or not entry_path.is_file():
        log_plugin_error(
            conn, plugin_id, f"entry_point {plugin['entry_point']!r} was not found inside the plugin's own folder.",
        )
        return {"ran": False, "reason": "entry_point_missing"}

    request = {
        "event": event_name,
        "payload": payload or {},
        "capabilities": plugin["capabilities"],
        "granted_permissions": sorted(plugin["permissions_granted"]),
        "plugin_data": list_plugin_data(conn, plugin_id),
    }

    try:
        result = subprocess.run(
            [sys.executable, str(entry_path)],
            input=json.dumps(request),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            cwd=str(plugin_dir),
        )
    except subprocess.TimeoutExpired:
        log_plugin_error(conn, plugin_id, f"Timed out after {timeout_seconds}s running event {event_name!r}.")
        return {"ran": False, "reason": "timeout"}
    except OSError as exc:
        log_plugin_error(conn, plugin_id, f"Could not start plugin process: {exc}")
        return {"ran": False, "reason": "spawn_failed"}

    if result.returncode != 0:
        log_plugin_error(
            conn, plugin_id, f"Exited with code {result.returncode} handling event {event_name!r}.",
            context={"stderr": result.stderr[:2000]},
        )
        return {"ran": False, "reason": "crashed", "stderr": result.stderr[:2000]}

    stdout = result.stdout or ""
    if len(stdout.encode("utf-8")) > MAX_RESPONSE_BYTES:
        log_plugin_error(conn, plugin_id, f"Response exceeded {MAX_RESPONSE_BYTES} bytes — refused.")
        return {"ran": False, "reason": "response_too_large"}

    try:
        response = json.loads(stdout) if stdout.strip() else {}
    except json.JSONDecodeError:
        log_plugin_error(conn, plugin_id, "Response was not valid JSON.", context={"stdout": stdout[:2000]})
        return {"ran": False, "reason": "invalid_response"}

    if not isinstance(response, dict):
        log_plugin_error(conn, plugin_id, "Response must be a JSON object.")
        return {"ran": False, "reason": "invalid_response"}

    requested_actions = response.get("actions") or []
    if not isinstance(requested_actions, list):
        log_plugin_error(conn, plugin_id, "'actions' must be a list.")
        return {"ran": False, "reason": "invalid_response"}

    executed, failed = [], []
    for action in requested_actions:
        if not isinstance(action, dict) or "type" not in action:
            failed.append({"error": "Each action must be an object with a 'type'."})
            continue
        handler = _ACTIONS.get(action["type"])
        if handler is None:
            failed.append({"type": action["type"], "error": f"Unknown action type: {action['type']!r}"})
            continue
        try:
            executed.append(handler(conn, plugin, action))
        except PluginActionError as exc:
            failed.append({"type": action["type"], "error": str(exc)})

    if failed:
        log_plugin_error(
            conn, plugin_id, f"{len(failed)} action(s) rejected handling event {event_name!r}.",
            context={"failed": failed},
        )

    return {"ran": True, "executed": executed, "failed": failed, "log": response.get("log")}
