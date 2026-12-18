"""Plugin SDK & Extension System (Part 15: PLUGIN SYSTEM, PLUGIN
CAPABILITIES, PLUGIN LIFECYCLE, PLUGIN PERMISSIONS, EVENT INTEGRATION,
COMMAND PALETTE, JOB SYSTEM, AUTOMATION, ERROR HANDLING).

"Plugins are optional. Dorwy must function perfectly without any
plugins." Every function below is additive — nothing in the rest of
the codebase calls into this module except the small, explicit
integration points documented where they happen (`cli.py`'s event
dispatch wrappers, alongside `automation.dispatch_event`).

PLUGINS ARE DATA FIRST, CODE SECOND. A plugin installs as a validated
manifest plus a set of declarative capability rows — real and useful
on its own (`list_capabilities(..., "automation_action")` tells every
other system what a plugin *claims* to do, even for a plugin with no
code at all, like a pure theme). `plugins/runtime.py` is what makes a
capability *actually run* for a plugin that declares an
`entry_point` — see that module's own docstring for the full design:
a subprocess-per-plugin model where the plugin process never touches
the database directly, only proposes actions in its JSON response,
each re-validated against this module's own permission/capability
checks before Dorwy's own trusted code executes it. Nothing in this
module changed to make that possible — the manifest/capability/
permission system here was already shaped for it.
"""

from __future__ import annotations

import json
import sqlite3

from dorwy.logs import service as log_service
from dorwy.notifications.service import notify
from dorwy.plugins.manifest import CAPABILITIES, EVENTS, PERMISSIONS, validate_manifest
from dorwy.settings.service import is_safe_mode_active

# "Disable failing plugins gracefully" (Part 15: ERROR HANDLING) — after
# this many recorded errors in a row, a plugin is disabled automatically
# rather than left silently misbehaving. Chosen the same way
# `MAX_AUTOMATION_DEPTH` and `MAJOR_RATING_CHANGE_THRESHOLD` were: large
# enough not to fire on one transient hiccup, small enough to actually
# protect the user.
PLUGIN_ERROR_DISABLE_THRESHOLD = 5

# Capability types that need a specific permission before a plugin may
# register one — not every capability implies a permission the spec
# names (e.g. "Theme" or "Health Check" don't touch anything sensitive
# enough to need one), so this is intentionally a partial mapping, not
# a rule that every capability needs gating.
CAPABILITY_REQUIRED_PERMISSION: dict[str, str] = {
    "command_palette_command": "register_commands",
    "notification_provider": "create_notifications",
    "background_job": "create_jobs",
    "timeline_event": "create_timeline_events",
    "metadata_provider": "read_metadata",
    "settings_page": "access_settings",
    "importer": "import_data",
    "exporter": "export_data",
}


def _require(value, allowed, label) -> None:
    if value not in allowed:
        raise ValueError(f"Unknown {label}: {value!r}. Expected one of {sorted(allowed)}")


def _deserialize_plugin(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["capabilities"] = json.loads(data.pop("capabilities_json") or "[]")
    data["permissions_requested"] = json.loads(data.pop("permissions_requested_json") or "[]")
    data["permissions_granted"] = json.loads(data.pop("permissions_granted_json") or "[]")
    data.pop("manifest_json", None)
    return data


def _require_plugin(conn: sqlite3.Connection, plugin_id: str) -> dict:
    plugin = get_plugin(conn, plugin_id)
    if plugin is None:
        raise ValueError(f"No such plugin: {plugin_id!r}")
    return plugin


# ---------------------------------------------------------------------
# Lifecycle (Part 15: PLUGIN LIFECYCLE — "Install, Enable, Disable,
# Update, Reload, Remove. Every action should preserve user data
# whenever possible.")
# ---------------------------------------------------------------------

def install_plugin(conn: sqlite3.Connection, manifest: dict) -> dict:
    errors = validate_manifest(manifest)
    if errors:
        raise ValueError("Invalid plugin manifest: " + "; ".join(errors))

    plugin_id = manifest["id"]
    if get_plugin(conn, plugin_id) is not None:
        raise ValueError(f"Plugin {plugin_id!r} is already installed. Use update_plugin to upgrade it.")

    capabilities = manifest.get("capabilities", [])
    permissions_requested = manifest.get("permissions", [])

    with conn:
        conn.execute(
            """
            INSERT INTO plugins
                (id, name, version, description, author, sdk_version, state,
                 capabilities_json, permissions_requested_json, permissions_granted_json,
                 manifest_json, entry_point)
            VALUES (?, ?, ?, ?, ?, ?, 'installed', ?, ?, '[]', ?, ?)
            """,
            (
                plugin_id,
                manifest["name"],
                manifest["version"],
                manifest.get("description"),
                manifest.get("author"),
                manifest["sdk_version"],
                json.dumps(capabilities),
                json.dumps(permissions_requested),
                json.dumps(manifest),
                manifest.get("entry_point"),
            ),
        )
        for event in manifest.get("subscribes_to", []):
            conn.execute(
                "INSERT OR IGNORE INTO plugin_event_subscriptions (plugin_id, event_name) VALUES (?, ?)",
                (plugin_id, event),
            )
    return get_plugin(conn, plugin_id)  # type: ignore[return-value]


def get_plugin(conn: sqlite3.Connection, plugin_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM plugins WHERE id = ?", (plugin_id,)).fetchone()
    return _deserialize_plugin(row) if row else None


def list_plugins(conn: sqlite3.Connection, state: str | None = None) -> list[dict]:
    if state is not None:
        rows = conn.execute("SELECT * FROM plugins WHERE state = ? ORDER BY name", (state,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM plugins ORDER BY name").fetchall()
    return [_deserialize_plugin(row) for row in rows]


def enable_plugin(conn: sqlite3.Connection, plugin_id: str) -> dict:
    plugin = _require_plugin(conn, plugin_id)
    missing = set(plugin["permissions_requested"]) - set(plugin["permissions_granted"])
    if missing:
        raise ValueError(
            f"Plugin {plugin_id!r} requests permission(s) not yet granted: {sorted(missing)}. "
            'Grant them first (Part 15: "Users approve permissions explicitly").'
        )
    with conn:
        conn.execute(
            "UPDATE plugins SET state = 'enabled', disabled_reason = NULL, updated_at = datetime('now') "
            "WHERE id = ?",
            (plugin_id,),
        )
    return get_plugin(conn, plugin_id)  # type: ignore[return-value]


def disable_plugin(conn: sqlite3.Connection, plugin_id: str, reason: str | None = None) -> dict:
    _require_plugin(conn, plugin_id)
    with conn:
        conn.execute(
            "UPDATE plugins SET state = 'disabled', disabled_reason = ?, updated_at = datetime('now') "
            "WHERE id = ?",
            (reason, plugin_id),
        )
    return get_plugin(conn, plugin_id)  # type: ignore[return-value]


def update_plugin(conn: sqlite3.Connection, plugin_id: str, manifest: dict) -> dict:
    """Upgrade an installed plugin to a new manifest (same id, a new
    version). Permissions the plugin already had granted survive the
    update *only* for permissions the new manifest still requests —
    approval doesn't silently carry over to something the user never
    saw (Part 15: PLUGIN PERMISSIONS). If that leaves an enabled plugin
    missing a now-required permission, it's disabled with a reason
    rather than left running under-permissioned.
    """
    existing = _require_plugin(conn, plugin_id)
    errors = validate_manifest(manifest)
    if errors:
        raise ValueError("Invalid plugin manifest: " + "; ".join(errors))
    if manifest["id"] != plugin_id:
        raise ValueError("A plugin update cannot change its own id.")

    new_requested = set(manifest.get("permissions", []))
    kept_granted = set(existing["permissions_granted"]) & new_requested
    missing_after_update = new_requested - kept_granted

    with conn:
        conn.execute(
            """
            UPDATE plugins
            SET name = ?, version = ?, description = ?, author = ?, sdk_version = ?,
                capabilities_json = ?, permissions_requested_json = ?, permissions_granted_json = ?,
                manifest_json = ?, entry_point = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                manifest["name"],
                manifest["version"],
                manifest.get("description"),
                manifest.get("author"),
                manifest["sdk_version"],
                json.dumps(manifest.get("capabilities", [])),
                json.dumps(sorted(new_requested)),
                json.dumps(sorted(kept_granted)),
                json.dumps(manifest),
                manifest.get("entry_point"),
                plugin_id,
            ),
        )
        conn.execute("DELETE FROM plugin_event_subscriptions WHERE plugin_id = ?", (plugin_id,))
        for event in manifest.get("subscribes_to", []):
            conn.execute(
                "INSERT OR IGNORE INTO plugin_event_subscriptions (plugin_id, event_name) VALUES (?, ?)",
                (plugin_id, event),
            )
        if existing["state"] == "enabled" and missing_after_update:
            conn.execute(
                "UPDATE plugins SET state = 'disabled', disabled_reason = ? WHERE id = ?",
                (
                    f"Update to v{manifest['version']} requests new permission(s) not yet granted: "
                    f"{sorted(missing_after_update)}",
                    plugin_id,
                ),
            )
    return get_plugin(conn, plugin_id)  # type: ignore[return-value]


def reload_plugin(conn: sqlite3.Connection, plugin_id: str) -> dict:
    plugin = _require_plugin(conn, plugin_id)
    if plugin["state"] != "enabled":
        raise ValueError(f"Plugin {plugin_id!r} must be enabled before it can be reloaded.")
    with conn:
        conn.execute(
            "UPDATE plugins SET last_reloaded_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
            (plugin_id,),
        )
    return get_plugin(conn, plugin_id)  # type: ignore[return-value]


def remove_plugin(conn: sqlite3.Connection, plugin_id: str, keep_data: bool = True) -> dict:
    """Uninstall a plugin. `plugin_capabilities`, `plugin_event_subscriptions`
    and `plugin_errors` always go with it (Part 15's "cascade" rows are
    registrations, not user data). `plugin_data` — the plugin's own
    settings/state — survives by default; pass `keep_data=False` to
    purge it too. See `plugin_data`'s own comment in the migration for
    why it isn't a foreign key.
    """
    _require_plugin(conn, plugin_id)
    with conn:
        if not keep_data:
            conn.execute("DELETE FROM plugin_data WHERE plugin_id = ?", (plugin_id,))
        conn.execute("DELETE FROM plugins WHERE id = ?", (plugin_id,))
    return {"id": plugin_id, "removed": True, "data_kept": keep_data}


# ---------------------------------------------------------------------
# Permissions (Part 15: PLUGIN PERMISSIONS — "Users approve permissions
# explicitly.")
# ---------------------------------------------------------------------

def grant_permission(conn: sqlite3.Connection, plugin_id: str, permission: str) -> dict:
    _require(permission, PERMISSIONS, "permission")
    plugin = _require_plugin(conn, plugin_id)
    if permission not in plugin["permissions_requested"]:
        raise ValueError(
            f"Plugin {plugin_id!r} never requested permission {permission!r} — nothing to grant."
        )
    granted = set(plugin["permissions_granted"])
    granted.add(permission)
    with conn:
        conn.execute(
            "UPDATE plugins SET permissions_granted_json = ?, updated_at = datetime('now') WHERE id = ?",
            (json.dumps(sorted(granted)), plugin_id),
        )
    return get_plugin(conn, plugin_id)  # type: ignore[return-value]


def revoke_permission(conn: sqlite3.Connection, plugin_id: str, permission: str) -> dict:
    """Revoking a permission an enabled plugin still needs disables it
    immediately — an enabled plugin's granted set must always be a
    superset of what it requests (see `enable_plugin`); revoking can't
    leave that invariant silently broken.
    """
    plugin = _require_plugin(conn, plugin_id)
    granted = set(plugin["permissions_granted"])
    granted.discard(permission)
    with conn:
        conn.execute(
            "UPDATE plugins SET permissions_granted_json = ?, updated_at = datetime('now') WHERE id = ?",
            (json.dumps(sorted(granted)), plugin_id),
        )
        if plugin["state"] == "enabled" and permission in plugin["permissions_requested"]:
            conn.execute(
                "UPDATE plugins SET state = 'disabled', disabled_reason = ? WHERE id = ?",
                (f"Permission revoked: {permission}", plugin_id),
            )
    return get_plugin(conn, plugin_id)  # type: ignore[return-value]


def list_permissions(conn: sqlite3.Connection, plugin_id: str) -> dict:
    plugin = _require_plugin(conn, plugin_id)
    return {
        "requested": plugin["permissions_requested"],
        "granted": plugin["permissions_granted"],
        "missing": sorted(set(plugin["permissions_requested"]) - set(plugin["permissions_granted"])),
    }


# ---------------------------------------------------------------------
# Plugin data — a plugin's own key/value settings.
# ---------------------------------------------------------------------

def set_plugin_data(conn: sqlite3.Connection, plugin_id: str, key: str, value: str | None) -> dict:
    with conn:
        conn.execute(
            """
            INSERT INTO plugin_data (plugin_id, key, value, updated_at)
            VALUES (?, ?, ?, datetime('now'))
            ON CONFLICT(plugin_id, key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (plugin_id, key, value),
        )
    return {"plugin_id": plugin_id, "key": key, "value": value}


def get_plugin_data(conn: sqlite3.Connection, plugin_id: str, key: str) -> str | None:
    row = conn.execute(
        "SELECT value FROM plugin_data WHERE plugin_id = ? AND key = ?", (plugin_id, key)
    ).fetchone()
    return row["value"] if row else None


def list_plugin_data(conn: sqlite3.Connection, plugin_id: str) -> dict[str, str | None]:
    rows = conn.execute("SELECT key, value FROM plugin_data WHERE plugin_id = ?", (plugin_id,)).fetchall()
    return {row["key"]: row["value"] for row in rows}


# ---------------------------------------------------------------------
# Capabilities (Part 15: PLUGIN CAPABILITIES, COMMAND PALETTE,
# AUTOMATION — "Future capabilities should require no architectural
# redesign," "Users should not distinguish between built-in and plugin
# commands.")
# ---------------------------------------------------------------------

def register_capability(
    conn: sqlite3.Connection,
    plugin_id: str,
    capability_type: str,
    capability_key: str,
    config: dict | None = None,
) -> dict:
    _require(capability_type, CAPABILITIES, "capability_type")
    plugin = _require_plugin(conn, plugin_id)
    if plugin["state"] != "enabled":
        raise ValueError(f"Plugin {plugin_id!r} must be enabled before it can register capabilities.")
    if capability_type not in plugin["capabilities"]:
        raise ValueError(
            f"Plugin {plugin_id!r} didn't declare capability {capability_type!r} in its manifest."
        )
    required_permission = CAPABILITY_REQUIRED_PERMISSION.get(capability_type)
    if required_permission and required_permission not in plugin["permissions_granted"]:
        raise ValueError(
            f"Capability {capability_type!r} requires permission {required_permission!r}, "
            f"which {plugin_id!r} hasn't been granted."
        )

    with conn:
        conn.execute(
            """
            INSERT INTO plugin_capabilities (plugin_id, capability_type, capability_key, config_json)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(plugin_id, capability_type, capability_key)
            DO UPDATE SET config_json = excluded.config_json
            """,
            (plugin_id, capability_type, capability_key, json.dumps(config or {})),
        )
    row = conn.execute(
        "SELECT * FROM plugin_capabilities WHERE plugin_id = ? AND capability_type = ? AND capability_key = ?",
        (plugin_id, capability_type, capability_key),
    ).fetchone()
    data = dict(row)
    data["config"] = json.loads(data.pop("config_json") or "{}")
    return data


def unregister_capability(
    conn: sqlite3.Connection, plugin_id: str, capability_type: str, capability_key: str
) -> None:
    with conn:
        conn.execute(
            "DELETE FROM plugin_capabilities WHERE plugin_id = ? AND capability_type = ? AND capability_key = ?",
            (plugin_id, capability_type, capability_key),
        )


def list_capabilities(
    conn: sqlite3.Connection,
    capability_type: str | None = None,
    plugin_id: str | None = None,
    enabled_only: bool = True,
) -> list[dict]:
    """The query every other system (Command Palette, Automation, ...)
    calls to see what plugins offer. `enabled_only=True` (the default,
    and what a live consumer should always use) filters out capabilities
    belonging to a disabled or not-yet-enabled plugin automatically —
    disabling a plugin makes its capabilities disappear without the
    caller needing to know why.
    """
    clauses, params = [], []
    if capability_type is not None:
        clauses.append("pc.capability_type = ?")
        params.append(capability_type)
    if plugin_id is not None:
        clauses.append("pc.plugin_id = ?")
        params.append(plugin_id)
    if enabled_only:
        clauses.append("p.state = 'enabled'")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT pc.*, p.name AS plugin_name, p.state AS plugin_state
        FROM plugin_capabilities pc
        JOIN plugins p ON p.id = pc.plugin_id
        {where}
        ORDER BY p.name, pc.capability_type, pc.capability_key
        """,
        params,
    ).fetchall()
    results = []
    for row in rows:
        data = dict(row)
        data["config"] = json.loads(data.pop("config_json") or "{}")
        results.append(data)
    return results


def list_plugin_commands(conn: sqlite3.Connection) -> list[dict]:
    """Convenience wrapper the Command Palette calls alongside its own
    static built-ins — see `CAPABILITY_REQUIRED_PERMISSION`'s note on
    `command_palette_command`."""
    return list_capabilities(conn, capability_type="command_palette_command")


# ---------------------------------------------------------------------
# Events (Part 15: EVENT INTEGRATION — "Plugins communicate through the
# Event System... should never directly modify unrelated systems.")
# ---------------------------------------------------------------------

def subscribe_event(conn: sqlite3.Connection, plugin_id: str, event_name: str) -> dict:
    _require(event_name, EVENTS, "event")
    _require_plugin(conn, plugin_id)
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO plugin_event_subscriptions (plugin_id, event_name) VALUES (?, ?)",
            (plugin_id, event_name),
        )
    return {"plugin_id": plugin_id, "event_name": event_name, "subscribed": True}


def unsubscribe_event(conn: sqlite3.Connection, plugin_id: str, event_name: str) -> None:
    with conn:
        conn.execute(
            "DELETE FROM plugin_event_subscriptions WHERE plugin_id = ? AND event_name = ?",
            (plugin_id, event_name),
        )


def list_event_subscriptions(conn: sqlite3.Connection, plugin_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT event_name FROM plugin_event_subscriptions WHERE plugin_id = ? ORDER BY event_name",
        (plugin_id,),
    ).fetchall()
    return [row["event_name"] for row in rows]


def dispatch_plugin_event(conn: sqlite3.Connection, event_name: str, payload: dict | None = None) -> list[dict]:
    """Called from `cli.py`'s command wrappers, the same integration
    point as `automation.dispatch_event` (see that module's own
    docstring for why event dispatch has to live in `cli.py` rather
    than inside the low-level service functions). Logs one
    `plugin_event_log` row per enabled, subscribed plugin — see the
    module docstring above for why that's a log entry and not a
    function call.
    """
    # Part 16: SAFE MODE — "Disable: Plugins." Every enabled plugin goes
    # inert without anyone toggling each one off by hand; see
    # `settings.is_safe_mode_active`'s own docstring.
    if is_safe_mode_active(conn):
        return []
    rows = conn.execute(
        """
        SELECT p.id AS plugin_id
        FROM plugin_event_subscriptions s
        JOIN plugins p ON p.id = s.plugin_id
        WHERE s.event_name = ? AND p.state = 'enabled'
        """,
        (event_name,),
    ).fetchall()
    payload_json = json.dumps(payload or {}, default=str)
    logged = []
    with conn:
        for row in rows:
            cursor = conn.execute(
                "INSERT INTO plugin_event_log (plugin_id, event_name, payload_json) VALUES (?, ?, ?)",
                (row["plugin_id"], event_name, payload_json),
            )
            logged.append(
                {"id": cursor.lastrowid, "plugin_id": row["plugin_id"], "event_name": event_name}
            )
    return logged


def list_plugin_event_log(conn: sqlite3.Connection, plugin_id: str, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM plugin_event_log WHERE plugin_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
        (plugin_id, limit),
    ).fetchall()
    results = []
    for row in rows:
        data = dict(row)
        data["payload"] = json.loads(data.pop("payload_json") or "{}")
        results.append(data)
    return results


# ---------------------------------------------------------------------
# Error handling (Part 15: ERROR HANDLING — "Plugin failures should
# never crash Dorwy. Disable failing plugins gracefully. Record
# errors. Notify the user calmly.")
# ---------------------------------------------------------------------

def log_plugin_error(
    conn: sqlite3.Connection, plugin_id: str, message: str, context: dict | None = None
) -> dict:
    plugin = _require_plugin(conn, plugin_id)
    with conn:
        conn.execute(
            "INSERT INTO plugin_errors (plugin_id, message, context_json) VALUES (?, ?, ?)",
            (plugin_id, message, json.dumps(context) if context else None),
        )
        new_count = plugin["error_count"] + 1
        conn.execute(
            "UPDATE plugins SET error_count = ?, updated_at = datetime('now') WHERE id = ?",
            (new_count, plugin_id),
        )
        auto_disabled = False
        if new_count >= PLUGIN_ERROR_DISABLE_THRESHOLD and plugin["state"] == "enabled":
            conn.execute(
                "UPDATE plugins SET state = 'disabled', disabled_reason = ? WHERE id = ?",
                (f"Disabled automatically after {new_count} consecutive errors.", plugin_id),
            )
            auto_disabled = True
    # Part 16: LOG VIEWER — every recorded plugin error also lands in
    # the general application log (a "warning" on its own, "error" if
    # it's the one that crossed the auto-disable threshold), so a
    # troubleshooting session doesn't need to know in advance that the
    # trouble was plugin-shaped to find it.
    log_service.log(
        conn, "error" if auto_disabled else "warning", f"plugin:{plugin_id}", message,
        context={"error_count": new_count, "auto_disabled": auto_disabled},
    )
    if auto_disabled:
        # "Notify the user calmly" — same pull-model bell every other
        # part's failures surface through, never a blocking dialog.
        notify(
            conn,
            "plugin_errors",
            f'"{plugin["name"]}" was disabled automatically',
            body=f"It failed {new_count} times in a row. Last error: {message}",
            priority="important",
        )
    return {"plugin_id": plugin_id, "error_count": new_count, "auto_disabled": auto_disabled}


def list_plugin_errors(conn: sqlite3.Connection, plugin_id: str, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM plugin_errors WHERE plugin_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
        (plugin_id, limit),
    ).fetchall()
    results = []
    for row in rows:
        data = dict(row)
        data["context"] = json.loads(data.pop("context_json")) if data.get("context_json") else None
        results.append(data)
    return results


def clear_plugin_errors(conn: sqlite3.Connection, plugin_id: str) -> dict:
    _require_plugin(conn, plugin_id)
    with conn:
        conn.execute("DELETE FROM plugin_errors WHERE plugin_id = ?", (plugin_id,))
        conn.execute(
            "UPDATE plugins SET error_count = 0, updated_at = datetime('now') WHERE id = ?", (plugin_id,)
        )
    return get_plugin(conn, plugin_id)  # type: ignore[return-value]
