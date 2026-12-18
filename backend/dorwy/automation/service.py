"""Automation Engine (Part 9: AUTOMATION ENGINE, EVENT SYSTEM &
PRODUCTIVITY WORKFLOWS).

"Every automation rule follows: Trigger, Conditions, Actions." A rule
is a row in `automation_rules`, not code — conditions and actions are
plain JSON that this module interprets, never `eval`'d.

The event side (Part 9: EVENT DRIVEN ARCHITECTURE — "Everything in
Dorwy generates Events... Automation listens to Events") is
:func:`dispatch_event`, called from `cli.py`'s command wrappers right
after the real thing happened (adding a bookmark, rating something,
completing an item, ...) — never from inside the low-level service
functions themselves, which would create an import cycle (this module
already imports `library`, `tags`, `bookmarks`, `journal`, `notes`,
`snapshots`, `notifications`, `collections`, `metadata`, `timeline` —
see docs/ARCHITECTURE.md for the full explanation).

Safety (Part 9: SAFETY — "Prevent infinite loops. Prevent recursive
rules. Prevent duplicate execution."):
  * `MAX_AUTOMATION_DEPTH` caps how many event-triggered "hops" one
    original event can cause (an action firing another rule, which
    fires another...).
  * A rule can never re-trigger itself within the same dispatch chain
    (`visited_rule_ids`).
  * `_set_boolean_field`-based actions (favorite/pin/archive/hide) are
    idempotent setters, not toggles — running the same rule twice in a
    row can never flip a value back and forth.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from dorwy.bookmarks.service import add_bookmark
from dorwy.collections.service import (
    add_media_to_collection,
    list_collections_for_media,
    remove_media_from_collection,
)
from dorwy.journal.service import add_journal_entry
from dorwy.library.service import get_media, set_archived, set_favorite, set_hidden, set_pinned
from dorwy.logs import service as log_service
from dorwy.metadata.service import EDITABLE_FIELDS, set_field_from_user
from dorwy.notes.service import add_note
from dorwy.notifications.service import notify
from dorwy.relationships.service import list_genres_for_media
from dorwy.settings.service import is_safe_mode_active
from dorwy.snapshots.service import create_snapshot
from dorwy.tags.service import list_tags_for_media, tag_media, untag_media
from dorwy.timeline.service import record_event

MAX_AUTOMATION_DEPTH = 3

# Events a rule can listen for. "schedule" is time-based rather than
# event-driven — see list_due_scheduled_rules / run_due_scheduled_rules.
TRIGGERS = (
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
    "schedule",
)

PRIORITIES = ("low", "normal", "high", "critical")
_PRIORITY_RANK = {"critical": 0, "high": 1, "normal": 2, "low": 3}

ACTION_TYPES = (
    "add_tag",
    "remove_tag",
    "add_collection",
    "remove_collection",
    "create_bookmark",
    "create_timeline_event",
    "create_notification",
    "set_favorite",
    "set_pinned",
    "set_archived",
    "set_hidden",
    "create_journal_entry",
    "create_snapshot",
    "create_note",
    "mark_metadata_verified",
)

# Actions a *scheduled* rule may use — it isn't about one media item,
# so anything that needs a media_id (add_tag, set_favorite, ...) is out.
SCHEDULE_SAFE_ACTION_TYPES = ("create_notification",)

CONDITION_FIELDS = (
    "media_type",
    "rating",
    "genre",
    "collection",
    "tag",
    "language",
    "country",
    "runtime_seconds",
    "year",
    "completed",
    "favorite",
    "pinned",
)

_UPDATABLE_FIELDS = {
    "name",
    "description",
    "group_name",
    "enabled",
    "priority",
    "sort_order",
    "trigger",
    "trigger_config",
    "conditions",
    "actions",
}

_FREQUENCY_SECONDS = {
    "daily": 24 * 3600,
    "weekly": 7 * 24 * 3600,
    "monthly": 30 * 24 * 3600,
    "yearly": 365 * 24 * 3600,
}


def _require(value, allowed, label) -> None:
    if value not in allowed:
        raise ValueError(f"Unknown {label}: {value!r}. Expected one of {allowed}")


# ---------------------------------------------------------------------
# Rule CRUD (Part 9: AUTOMATION LIBRARY)
# ---------------------------------------------------------------------

def _deserialize_rule(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["conditions"] = json.loads(data.pop("conditions_json") or "[]")
    data["actions"] = json.loads(data.pop("actions_json") or "[]")
    trigger_config_json = data.pop("trigger_config_json", None)
    data["trigger_config"] = json.loads(trigger_config_json) if trigger_config_json else None
    data["enabled"] = bool(data["enabled"])
    return data


def create_rule(
    conn: sqlite3.Connection,
    name: str,
    trigger: str,
    actions: list[dict],
    conditions: list[dict] | None = None,
    description: str | None = None,
    group_name: str | None = None,
    priority: str = "normal",
    sort_order: int = 0,
    trigger_config: dict | None = None,
    enabled: bool = True,
) -> dict:
    _require(trigger, TRIGGERS, "trigger")
    _require(priority, PRIORITIES, "priority")
    conditions = conditions or []
    actions = actions or []
    for condition in conditions:
        _require(condition.get("field"), CONDITION_FIELDS, "condition field")
    allowed_actions = SCHEDULE_SAFE_ACTION_TYPES if trigger == "schedule" else ACTION_TYPES
    for action in actions:
        _require(action.get("type"), allowed_actions, "action type")

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO automation_rules
                (name, description, group_name, enabled, priority, sort_order,
                 trigger, trigger_config_json, conditions_json, actions_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                description,
                group_name,
                1 if enabled else 0,
                priority,
                sort_order,
                trigger,
                json.dumps(trigger_config) if trigger_config else None,
                json.dumps(conditions),
                json.dumps(actions),
            ),
        )
    return get_rule(conn, cursor.lastrowid)  # type: ignore[return-value]


def get_rule(conn: sqlite3.Connection, rule_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM automation_rules WHERE id = ?", (rule_id,)).fetchone()
    return _deserialize_rule(row) if row else None


def list_rules(
    conn: sqlite3.Connection, group_name: str | None = None, enabled_only: bool = False
) -> list[dict]:
    clauses, params = [], []
    if group_name is not None:
        clauses.append("group_name = ?")
        params.append(group_name)
    if enabled_only:
        clauses.append("enabled = 1")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM automation_rules {where} ORDER BY sort_order ASC, id ASC", params
    ).fetchall()
    return [_deserialize_rule(row) for row in rows]


def update_rule(conn: sqlite3.Connection, rule_id: int, **fields) -> dict:
    if get_rule(conn, rule_id) is None:
        raise ValueError(f"No such rule: {rule_id}")
    unknown = set(fields) - _UPDATABLE_FIELDS
    if unknown:
        raise ValueError(f"Unknown field(s): {sorted(unknown)}")

    columns, values = [], []
    for key, value in fields.items():
        if key == "priority":
            _require(value, PRIORITIES, "priority")
        if key == "trigger":
            _require(value, TRIGGERS, "trigger")
        if key in ("conditions", "actions", "trigger_config"):
            columns.append(f"{key}_json = ?")
            values.append(json.dumps(value) if value is not None else None)
        elif key == "enabled":
            columns.append("enabled = ?")
            values.append(1 if value else 0)
        else:
            columns.append(f"{key} = ?")
            values.append(value)
    columns.append("updated_at = datetime('now')")
    values.append(rule_id)

    with conn:
        conn.execute(f"UPDATE automation_rules SET {', '.join(columns)} WHERE id = ?", values)
    return get_rule(conn, rule_id)  # type: ignore[return-value]


def enable_rule(conn: sqlite3.Connection, rule_id: int) -> dict:
    return update_rule(conn, rule_id, enabled=True)


def disable_rule(conn: sqlite3.Connection, rule_id: int) -> dict:
    return update_rule(conn, rule_id, enabled=False)


def delete_rule(conn: sqlite3.Connection, rule_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM automation_rules WHERE id = ?", (rule_id,))


def duplicate_rule(conn: sqlite3.Connection, rule_id: int, new_name: str | None = None) -> dict:
    original = get_rule(conn, rule_id)
    if original is None:
        raise ValueError(f"No such rule: {rule_id}")
    return create_rule(
        conn,
        name=new_name or f"{original['name']} (copy)",
        trigger=original["trigger"],
        actions=original["actions"],
        conditions=original["conditions"],
        description=original["description"],
        group_name=original["group_name"],
        priority=original["priority"],
        sort_order=original["sort_order"],
        trigger_config=original["trigger_config"],
        enabled=False,  # a duplicate starts disabled — never silently double a rule's effects
    )


def export_rule(conn: sqlite3.Connection, rule_id: int) -> dict:
    """A plain, shareable dict (Part 9: "Rules should be shareable") —
    strips the database id and timestamps, keeps everything that
    defines the rule's behavior."""
    rule = get_rule(conn, rule_id)
    if rule is None:
        raise ValueError(f"No such rule: {rule_id}")
    return {
        key: rule[key]
        for key in (
            "name",
            "description",
            "group_name",
            "priority",
            "sort_order",
            "trigger",
            "trigger_config",
            "conditions",
            "actions",
        )
    }


def import_rule(conn: sqlite3.Connection, rule_data: dict) -> dict:
    """The other half of export_rule: always imports disabled, so a
    shared rule never silently starts acting on someone's library the
    moment it's imported — Part 9's "never surprise the user"."""
    return create_rule(conn, enabled=False, **rule_data)


# ---------------------------------------------------------------------
# Condition evaluation (Part 9: CONDITIONS)
# ---------------------------------------------------------------------

def _condition_matches(conn: sqlite3.Connection, media: dict, condition: dict) -> bool:
    field = condition["field"]
    operator = condition.get("operator", "equals")
    value = condition.get("value")

    if field == "media_type":
        return media["media_type"] == value
    if field == "rating":
        current = media.get("current_rating")
        if current is None:
            return False
        return current >= value if operator == "at_least" else current <= value
    if field == "genre":
        names = {g["name"] for g in list_genres_for_media(conn, media["id"])}
        return value in names
    if field == "tag":
        names = {t["name"] for t in list_tags_for_media(conn, media["id"])}
        return value in names
    if field == "collection":
        ids = {c["id"] for c in list_collections_for_media(conn, media["id"])}
        return value in ids
    if field == "language":
        return media.get("language") == value
    if field == "country":
        return media.get("country") == value
    if field == "runtime_seconds":
        runtime = media.get("runtime_seconds")
        if runtime is None:
            return False
        return runtime >= value if operator == "at_least" else runtime <= value
    if field == "year":
        release_date = media.get("release_date")
        if not release_date or len(release_date) < 4:
            return False
        year = int(release_date[:4])
        return year >= value if operator == "at_least" else year <= value
    if field in ("completed", "favorite", "pinned"):
        return bool(media.get(field)) == bool(value)
    raise ValueError(f"Unknown condition field: {field!r}")


def rule_matches(conn: sqlite3.Connection, rule: dict, media: dict) -> bool:
    return all(_condition_matches(conn, media, condition) for condition in rule["conditions"])


# ---------------------------------------------------------------------
# Action execution (Part 9: ACTIONS)
# ---------------------------------------------------------------------

def _execute_action(
    conn: sqlite3.Connection, action: dict, media_id: int, depth: int, visited: set[int]
) -> dict:
    action_type = action["type"]

    if action_type == "add_tag":
        tag_media(conn, media_id, action["tag_name"])
        dispatch_event(conn, "tag_added", media_id, depth=depth + 1, _visited_rule_ids=visited)
    elif action_type == "remove_tag":
        untag_media(conn, media_id, action["tag_name"])
    elif action_type == "add_collection":
        add_media_to_collection(conn, media_id, action["collection_id"])
        dispatch_event(conn, "collection_changed", media_id, depth=depth + 1, _visited_rule_ids=visited)
    elif action_type == "remove_collection":
        remove_media_from_collection(conn, media_id, action["collection_id"])
    elif action_type == "create_bookmark":
        add_bookmark(conn, media_id, action.get("timestamp_seconds", 0), name=action.get("name"))
    elif action_type == "create_timeline_event":
        record_event(conn, media_id, action.get("event_type", "milestone"))
    elif action_type == "create_notification":
        notify(
            conn,
            action.get("category", "history_events"),
            action["title"],
            body=action.get("body"),
            priority=action.get("priority", "normal"),
            media_id=media_id,
        )
    elif action_type == "set_favorite":
        before = get_media(conn, media_id)
        result = set_favorite(conn, media_id, bool(action.get("value", True)))
        if before is not None and bool(before.get("favorite")) != bool(result.get("favorite")):
            dispatch_event(
                conn,
                "favorited" if result.get("favorite") else "unfavorited",
                media_id,
                depth=depth + 1,
                _visited_rule_ids=visited,
            )
    elif action_type == "set_pinned":
        before = get_media(conn, media_id)
        result = set_pinned(conn, media_id, bool(action.get("value", True)))
        if before is not None and bool(before.get("pinned")) != bool(result.get("pinned")):
            dispatch_event(
                conn,
                "pinned" if result.get("pinned") else "unpinned",
                media_id,
                depth=depth + 1,
                _visited_rule_ids=visited,
            )
    elif action_type == "set_archived":
        set_archived(conn, media_id, bool(action.get("value", True)))
    elif action_type == "set_hidden":
        set_hidden(conn, media_id, bool(action.get("value", True)))
    elif action_type == "create_journal_entry":
        add_journal_entry(conn, media_id, action["content"])
    elif action_type == "create_snapshot":
        create_snapshot(conn, media_id, label=action.get("label"), trigger="automation_rule")
    elif action_type == "create_note":
        add_note(conn, media_id, action["content"])
    elif action_type == "mark_metadata_verified":
        field_name = action["field_name"]
        if field_name not in EDITABLE_FIELDS:
            raise ValueError(f"'{field_name}' is not an editable metadata field")
        media = get_media(conn, media_id)
        set_field_from_user(
            conn, media_id, field_name, media.get(field_name), reason="Marked verified by automation rule"
        )
    else:
        raise ValueError(f"Unknown action type: {action_type!r}")

    return action


# ---------------------------------------------------------------------
# Event dispatch (Part 9: EVENT DRIVEN ARCHITECTURE)
# ---------------------------------------------------------------------

def dispatch_event(
    conn: sqlite3.Connection,
    event: str,
    media_id: int | None,
    depth: int = 0,
    _visited_rule_ids: set[int] | None = None,
) -> list[dict]:
    """Run every enabled rule listening for `event` against `media_id`,
    in priority then sort_order then id, logging each run that actually
    matched. Call sites are the `_cmd_*` wrappers in `cli.py`, always
    with depth=0 for a real, top-level, user-caused event; this
    function calls itself with depth+1 for actions that cause further
    events, capped at MAX_AUTOMATION_DEPTH.
    """
    if media_id is None or depth > MAX_AUTOMATION_DEPTH:
        return []
    # Part 16: SAFE MODE — "Disable: Automation." An already-enabled
    # rule goes inert the instant Safe Mode is active, with nothing
    # further to toggle by hand; see `settings.is_safe_mode_active`'s
    # own docstring for the full picture of what Safe Mode quiets.
    if is_safe_mode_active(conn):
        return []
    visited = _visited_rule_ids if _visited_rule_ids is not None else set()

    rows = conn.execute(
        "SELECT * FROM automation_rules WHERE trigger = ? AND enabled = 1", (event,)
    ).fetchall()
    rules = sorted(
        (_deserialize_rule(row) for row in rows),
        key=lambda rule: (_PRIORITY_RANK[rule["priority"]], rule["sort_order"], rule["id"]),
    )

    media = get_media(conn, media_id)
    if media is None:
        return []

    # Freeze which rules match *before* executing any actions. Without
    # this, an earlier rule's action (e.g. adding a tag) could cause a
    # later rule in this same pass to spuriously start matching too —
    # bypassing the depth cap entirely, since that would happen inside
    # one dispatch_event call rather than through the recursive calls
    # depth actually guards. Anything a rule's action causes belongs to
    # the *next* dispatch (depth + 1), never this one.
    matching_rules = [
        rule for rule in rules if rule["id"] not in visited and rule_matches(conn, rule, media)
    ]

    results = []
    for rule in matching_rules:
        if rule["id"] in visited:
            continue  # Part 9: SAFETY — "Prevent recursive rules"
        visited.add(rule["id"])
        performed: list[dict] = []
        error: str | None = None
        try:
            for action in rule["actions"]:
                performed.append(_execute_action(conn, action, media_id, depth, visited))
        except Exception as exc:  # noqa: BLE001 — one bad rule must never break the others
            error = str(exc)

        with conn:
            conn.execute(
                "UPDATE automation_rules SET last_run_at = datetime('now') WHERE id = ?", (rule["id"],)
            )
            conn.execute(
                """
                INSERT INTO automation_rule_runs (rule_id, media_id, triggered_by, actions_performed_json, error)
                VALUES (?, ?, ?, ?, ?)
                """,
                (rule["id"], media_id, event, json.dumps(performed), error),
            )
        if error is not None:
            # Part 16: LOG VIEWER — same "everything cross-cutting lands
            # here too" treatment as job failures and plugin errors;
            # `automation_rule_runs.error` above is this run's own
            # record, this is the general application log.
            log_service.log(conn, "error", f"automation:{rule['name']}", error, context={"rule_id": rule["id"]})
        results.append(
            {
                "rule_id": rule["id"],
                "rule_name": rule["name"],
                "matched": True,
                "actions_performed": performed,
                "error": error,
            }
        )
    return results


# ---------------------------------------------------------------------
# Rule testing (Part 9: RULE TESTING — "Run Rule, Preview Results,
# Confirm, Execute. Never require guessing.")
# ---------------------------------------------------------------------

def test_rule(conn: sqlite3.Connection, rule_id: int, media_id: int) -> dict:
    """A dry run: evaluates conditions for real, never calls a single
    action. Nothing here can change data."""
    rule = get_rule(conn, rule_id)
    if rule is None:
        raise ValueError(f"No such rule: {rule_id}")
    media = get_media(conn, media_id)
    if media is None:
        raise ValueError(f"No such media item: {media_id}")

    matched = rule_matches(conn, rule, media)
    return {
        "rule_id": rule_id,
        "media_id": media_id,
        "would_match": matched,
        "would_perform": rule["actions"] if matched else [],
    }


# ---------------------------------------------------------------------
# Rule run history (Part 9: RULE HISTORY)
# ---------------------------------------------------------------------

def list_rule_runs(
    conn: sqlite3.Connection, rule_id: int | None = None, media_id: int | None = None, limit: int = 50
) -> list[dict]:
    clauses, params = [], []
    if rule_id is not None:
        clauses.append("automation_rule_runs.rule_id = ?")
        params.append(rule_id)
    if media_id is not None:
        clauses.append("automation_rule_runs.media_id = ?")
        params.append(media_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)

    rows = conn.execute(
        f"""
        SELECT automation_rule_runs.*, automation_rules.name AS rule_name
        FROM automation_rule_runs
        JOIN automation_rules ON automation_rules.id = automation_rule_runs.rule_id
        {where}
        ORDER BY automation_rule_runs.executed_at DESC, automation_rule_runs.id DESC
        LIMIT ?
        """,
        params,
    ).fetchall()

    results = []
    for row in rows:
        entry = dict(row)
        entry["actions_performed"] = json.loads(entry.pop("actions_performed_json") or "[]")
        results.append(entry)
    return results


def clear_rule_runs(conn: sqlite3.Connection) -> int:
    """Part 9: LOGGING — 'Users may clear logs.'"""
    with conn:
        cursor = conn.execute("DELETE FROM automation_rule_runs")
    return cursor.rowcount


# ---------------------------------------------------------------------
# Scheduled automation (Part 9: SCHEDULED AUTOMATION, NOTIFICATION
# AUTOMATION). Deliberately simple interval math, not full calendar
# semantics — see docs/ARCHITECTURE.md.
# ---------------------------------------------------------------------

def is_schedule_due(rule: dict, now: datetime | None = None) -> bool:
    config = rule.get("trigger_config") or {}
    period = _FREQUENCY_SECONDS.get(config.get("frequency"))
    if period is None:
        return False
    now = now or datetime.now()
    last_run = rule.get("last_run_at")
    if not last_run:
        return True
    last_run_dt = datetime.fromisoformat(last_run.replace(" ", "T"))
    return (now - last_run_dt).total_seconds() >= period


def list_due_scheduled_rules(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM automation_rules WHERE trigger = 'schedule' AND enabled = 1"
    ).fetchall()
    return [rule for rule in (_deserialize_rule(row) for row in rows) if is_schedule_due(rule, now)]


def run_due_scheduled_rules(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict]:
    """Meant to be called periodically — a Rust-side timer while the
    app is open (see docs/ARCHITECTURE.md), or manually via the
    `run_due_scheduled_rules` CLI command. Not a live push on its own."""
    results = []
    for rule in list_due_scheduled_rules(conn, now):
        performed: list[dict] = []
        error: str | None = None
        try:
            for action in rule["actions"]:
                if action["type"] not in SCHEDULE_SAFE_ACTION_TYPES:
                    raise ValueError(
                        f"Scheduled rules only support {SCHEDULE_SAFE_ACTION_TYPES}, got {action['type']!r}"
                    )
                notify(
                    conn,
                    action.get("category", "history_events"),
                    action["title"],
                    body=action.get("body"),
                    priority=action.get("priority", "normal"),
                )
                performed.append(action)
        except Exception as exc:  # noqa: BLE001
            error = str(exc)

        with conn:
            conn.execute(
                "UPDATE automation_rules SET last_run_at = datetime('now') WHERE id = ?", (rule["id"],)
            )
            conn.execute(
                """
                INSERT INTO automation_rule_runs (rule_id, media_id, triggered_by, actions_performed_json, error)
                VALUES (?, NULL, 'schedule', ?, ?)
                """,
                (rule["id"], json.dumps(performed), error),
            )
        if error is not None:
            log_service.log(conn, "error", f"automation:{rule['name']}", error, context={"rule_id": rule["id"]})
        results.append(
            {"rule_id": rule["id"], "rule_name": rule["name"], "actions_performed": performed, "error": error}
        )
    return results
