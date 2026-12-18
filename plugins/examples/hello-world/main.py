#!/usr/bin/env python3
"""Dorwy example plugin — Hello World.

This is a complete, working reference implementation of the runtime
contract described in backend/dorwy/plugins/runtime.py's own module
docstring. It reads exactly one JSON object from stdin and writes
exactly one JSON object to stdout, and does nothing else: no database
connection, no import of any Dorwy module, no network access. Every
effect it wants Dorwy to actually perform is *proposed* as an
"action" — Dorwy's own trusted code decides whether each one is
actually allowed to happen, based on this plugin's own manifest
(manifest.json, alongside this file).
"""

import json
import sys


def main() -> None:
    request = json.loads(sys.stdin.read())
    event = request.get("event")
    payload = request.get("payload") or {}
    plugin_data = request.get("plugin_data") or {}

    run_count = int(plugin_data.get("run_count", "0")) + 1

    actions = [
        {"type": "set_plugin_data", "key": "run_count", "value": str(run_count)},
    ]

    media_id = payload.get("media_id")
    if event == "media_imported" and isinstance(media_id, int):
        actions.append({
            "type": "create_timeline_event",
            "media_id": media_id,
            "event_type": "hello_world_greeting",
            "icon": "sparkles",
        })

    response = {
        "actions": actions,
        "log": f"Hello World has now run {run_count} time(s); last event was {event!r}.",
    }
    json.dump(response, sys.stdout)


if __name__ == "__main__":
    main()
