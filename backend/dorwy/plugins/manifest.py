"""Plugin manifest schema (Part 15: PLUGIN SYSTEM, PLUGIN CAPABILITIES,
PLUGIN PERMISSIONS).

A manifest is a plain JSON object a plugin author writes by hand — no
build step, no code to trust yet. Validation here only checks *shape*
(required fields present, capabilities/permissions/sdk_version are
values Dorwy actually recognizes); it says nothing about whether the
plugin behaves well, which is what permissions, sandboxing-by-data
(see the module docstring in `db/migrations/0010_...sql`), and the
error-count auto-disable in `service.py` are for.
"""

from __future__ import annotations

import re

# Part 15: PLUGIN CAPABILITIES lists these verbatim; the identifiers
# below are the same list lowercased and underscored so they read the
# same way every other snake_case vocabulary in this codebase does
# (ACTION_TYPES, TRIGGERS, ...).
CAPABILITIES = (
    "metadata_provider",
    "artwork_provider",
    "importer",
    "exporter",
    "theme",
    "workspace",
    "automation_action",
    "automation_trigger",
    "notification_provider",
    "timeline_event",
    "media_type",
    "search_provider",
    "statistics_provider",
    "health_check",
    "background_job",
    "command_palette_command",
    "settings_page",
    "ui_panel",
    "context_menu_action",
)

# Part 15: PLUGIN PERMISSIONS, same treatment.
PERMISSIONS = (
    "read_database",
    "create_timeline_events",
    "create_notifications",
    "create_jobs",
    "read_metadata",
    "register_commands",
    "access_settings",
    "import_data",
    "export_data",
)

# Part 15: EVENT INTEGRATION's own examples, plus the automation
# engine's real trigger vocabulary (a plugin subscribing to
# "rating_changed" means the same event either way — one event bus,
# not two). Workspace/theme events are kept even though no `workspaces`
# table exists yet (see docs/ARCHITECTURE.md) — subscribing to an event
# that never fires yet is harmless, and the vocabulary shouldn't have
# to be redesigned once workspaces land.
EVENTS = (
    "media_imported",
    "media_completed",
    "rating_changed",
    "bookmark_created",
    "favorited",
    "unfavorited",
    "pinned",
    "unpinned",
    "tag_added",
    "journal_entry_created",
    "note_created",
    "reply_added",
    "snapshot_created",
    "collection_changed",
    "job_finished",
    "theme_changed",
    "workspace_changed",
)

STATES = ("installed", "enabled", "disabled")

SUPPORTED_SDK_VERSIONS = ("1.0",)

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,127}$")
_VERSION_RE = re.compile(r"^\d+\.\d+(\.\d+)?$")
# Plain filename only: no directory separators, no leading dot-dot.
# `runtime.py` joins this straight onto `plugins_dir / plugin_id /`,
# so this is the one thing standing between a hand-edited manifest and
# a path escaping that folder — same "Zip Slip"-shaped concern as
# `portability/service.py`'s `_resolve_within`, checked at the source
# instead of at extraction time since there's no archive to extract
# here at all.
_ENTRY_POINT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")

REQUIRED_FIELDS = ("id", "name", "version", "sdk_version")


def validate_manifest(manifest: dict) -> list[str]:
    """Return a list of validation errors; empty means the manifest is
    well-formed enough to install. Never raises — callers decide what
    to do with a non-empty list (``install_plugin`` raises ``ValueError``
    joining them, but a future "preview install" UI can show them
    inline instead)."""
    errors: list[str] = []

    if not isinstance(manifest, dict):
        return ["Manifest must be a JSON object."]

    for field in REQUIRED_FIELDS:
        if not manifest.get(field):
            errors.append(f"Missing required field: {field!r}")

    plugin_id = manifest.get("id")
    if isinstance(plugin_id, str) and plugin_id and not _ID_RE.match(plugin_id):
        errors.append(
            "Plugin id must be lowercase letters, digits, '.', '_' or '-', "
            "at least 3 characters (e.g. 'com.example.my-plugin')."
        )

    version = manifest.get("version")
    if isinstance(version, str) and version and not _VERSION_RE.match(version):
        errors.append(f"Plugin version {version!r} is not a plain semver-like string (e.g. '1.0.0').")

    sdk_version = manifest.get("sdk_version")
    if sdk_version is not None and sdk_version not in SUPPORTED_SDK_VERSIONS:
        errors.append(
            f"Unsupported sdk_version {sdk_version!r}. Supported: {sorted(SUPPORTED_SDK_VERSIONS)}"
        )

    capabilities = manifest.get("capabilities", [])
    if not isinstance(capabilities, list):
        errors.append("'capabilities' must be a list.")
    else:
        for capability in capabilities:
            if capability not in CAPABILITIES:
                errors.append(f"Unknown capability: {capability!r}. Known: {sorted(CAPABILITIES)}")

    permissions = manifest.get("permissions", [])
    if not isinstance(permissions, list):
        errors.append("'permissions' must be a list.")
    else:
        for permission in permissions:
            if permission not in PERMISSIONS:
                errors.append(f"Unknown permission: {permission!r}. Known: {sorted(PERMISSIONS)}")

    events = manifest.get("subscribes_to", [])
    if not isinstance(events, list):
        errors.append("'subscribes_to' must be a list.")
    else:
        for event in events:
            if event not in EVENTS:
                errors.append(f"Unknown event: {event!r}. Known: {sorted(EVENTS)}")

    entry_point = manifest.get("entry_point")
    if entry_point is not None:
        if not isinstance(entry_point, str) or not _ENTRY_POINT_RE.match(entry_point):
            errors.append(
                "'entry_point' must be a plain filename with no path separators "
                "(e.g. 'main.py') — not a path, and never containing '..'."
            )

    return errors
