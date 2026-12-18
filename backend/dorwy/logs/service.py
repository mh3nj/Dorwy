"""The application log (Part 16: LOG VIEWER, ERROR REPORTING).

Distinct from three other logs this codebase already has, each scoped
to one domain: `history` (Part 3 — user-facing actions like "added a
note"), `plugin_errors` (Part 15 — one plugin's own failure count),
and `automation_rule_runs.error` (Part 9 — one rule run's own error).
This one is deliberately general — a plain, severity-leveled record of
things worth a developer or a troubleshooting user seeing across the
whole app, independent of which domain caused them. Real call sites
are documented at each `log(...)` call in `cli.py`, `jobs/service.py`,
`automation/service.py`, and `plugins/service.py` — not simulated here.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3

LEVELS = ("debug", "info", "warning", "error")

# Logs are operational exhaust, not user data — unbounded growth serves
# no one. Trimmed opportunistically on write rather than needing a
# background job (Part 13's own pattern doesn't apply here: this isn't
# expensive enough to need one).
MAX_LOG_ROWS = 5000


def log(conn: sqlite3.Connection, level: str, component: str, message: str, context: dict | None = None) -> dict:
    if level not in LEVELS:
        raise ValueError(f"Unknown log level: {level!r}. Expected one of {LEVELS}")
    with conn:
        cursor = conn.execute(
            "INSERT INTO logs (level, component, message, context_json) VALUES (?, ?, ?, ?)",
            (level, component, message, json.dumps(context, default=str) if context is not None else None),
        )
        total = conn.execute("SELECT COUNT(*) AS n FROM logs").fetchone()["n"]
        if total > MAX_LOG_ROWS:
            conn.execute(
                "DELETE FROM logs WHERE id IN (SELECT id FROM logs ORDER BY id ASC LIMIT ?)",
                (total - MAX_LOG_ROWS,),
            )
    row = conn.execute("SELECT * FROM logs WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return _deserialize(row)


def _deserialize(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["context"] = json.loads(data.pop("context_json")) if data.get("context_json") else None
    return data


def list_logs(
    conn: sqlite3.Connection,
    level: str | list[str] | None = None,
    component: str | None = None,
    search: str | None = None,
    limit: int = 200,
) -> list[dict]:
    """Filtering + searching, per Part 16: LOG VIEWER. `search` matches
    against the message text (a plain `LIKE`, not FTS — this is an
    operational log meant to be skimmed by a person actively
    troubleshooting, not a corpus worth indexing). `level` accepts a
    single level, a list ("warning or error together" — the kind of
    filter a person actually reaches for when triaging), or `None` for
    every level.
    """
    clauses, params = [], []
    if isinstance(level, str):
        clauses.append("level = ?")
        params.append(level)
    elif level:
        for lvl in level:
            if lvl not in LEVELS:
                raise ValueError(f"Unknown log level: {lvl!r}. Expected one of {LEVELS}")
        clauses.append(f"level IN ({', '.join('?' for _ in level)})")
        params.extend(level)
    if component is not None:
        clauses.append("component = ?")
        params.append(component)
    if search:
        clauses.append("message LIKE ?")
        params.append(f"%{search}%")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    rows = conn.execute(
        f"SELECT * FROM logs {where} ORDER BY created_at DESC, id DESC LIMIT ?", params
    ).fetchall()
    return [_deserialize(row) for row in rows]


def list_components(conn: sqlite3.Connection) -> list[str]:
    """Every distinct component that has logged something — populates
    the Log Viewer's filter dropdown without the caller guessing."""
    rows = conn.execute("SELECT DISTINCT component FROM logs ORDER BY component").fetchall()
    return [row["component"] for row in rows]


def clear_logs(conn: sqlite3.Connection) -> int:
    with conn:
        count = conn.execute("SELECT COUNT(*) AS n FROM logs").fetchone()["n"]
        conn.execute("DELETE FROM logs")
    return count


def export_logs(
    conn: sqlite3.Connection, format: str = "markdown", level: str | list[str] | None = None, limit: int = 500
) -> str:
    entries = list_logs(conn, level=level, limit=limit)
    if format == "json":
        return json.dumps(entries, indent=2, default=str)
    if format == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["id", "level", "component", "message", "created_at"])
        for entry in entries:
            writer.writerow([entry["id"], entry["level"], entry["component"], entry["message"], entry["created_at"]])
        return buffer.getvalue()
    if format == "markdown":
        lines = ["# Dorwy Log Export", ""]
        for entry in entries:
            lines.append(f"- `{entry['created_at']}` **[{entry['level'].upper()}]** `{entry['component']}` — {entry['message']}")
        return "\n".join(lines)
    raise ValueError(f"Unknown export format: {format!r}. Expected one of ['csv', 'json', 'markdown']")
