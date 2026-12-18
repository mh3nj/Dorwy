"""End-to-end tests for dorwy.cli — the exact contract the Rust side relies on.

These invoke the module as a real subprocess (JSON on stdin, JSON on
stdout) rather than importing `main()` directly, so a passing test here
means the Tauri `python_bridge.rs` wrapper will work as designed.
"""

import ast
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class TestCommandsDictHasNoDuplicateKeys(unittest.TestCase):
    """A regression guard for exactly the bug Part 15's own build
    tripped over once: two entries in `cli.py`'s `COMMANDS` dict
    literal sharing the same string key. Python doesn't error on that —
    it just silently keeps the last one and drops the first, which
    quietly deletes a working command with no traceback anywhere. This
    parses the dict literal itself (via `ast`, not a regex) so it
    catches the mistake regardless of which two commands collide next.
    """

    def test_no_duplicate_static_command_keys(self):
        source = (BACKEND_ROOT / "dorwy" / "cli.py").read_text()
        tree = ast.parse(source)

        commands_dict = None
        for node in ast.walk(tree):
            if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", None) == "COMMANDS":
                commands_dict = node.value
                break
        self.assertIsNotNone(commands_dict, "Could not find the COMMANDS dict literal in cli.py")
        self.assertIsInstance(commands_dict, ast.Dict)

        keys = [k.value for k in commands_dict.keys if isinstance(k, ast.Constant)]
        seen: dict[str, int] = {}
        duplicates = []
        for key in keys:
            seen[key] = seen.get(key, 0) + 1
            if seen[key] == 2:
                duplicates.append(key)
        self.assertEqual(
            duplicates, [], f"Duplicate COMMANDS keys silently shadow an earlier command: {duplicates}"
        )


def run_cli(payload: dict) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "dorwy.cli"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=str(BACKEND_ROOT),
        timeout=10,
    )
    stdout = proc.stdout.strip()
    if not stdout:
        raise AssertionError(f"CLI produced no stdout. stderr was:\n{proc.stderr}")
    return json.loads(stdout.splitlines()[-1])


class TestCliContract(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmp.name) / "library.db")

    def tearDown(self):
        self._tmp.cleanup()

    def test_init_library(self):
        response = run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["data"]["applied_migrations"][0]["version"], 1)

    def test_unknown_command_returns_ok_false(self):
        response = run_cli({"command": "not_a_real_command", "args": {}, "db_path": self.db_path})
        self.assertFalse(response["ok"])
        self.assertIn("Unknown command", response["error"])

    def test_missing_db_path_returns_ok_false(self):
        response = run_cli({"command": "list_media", "args": {}})
        self.assertFalse(response["ok"])

    def test_full_round_trip_through_the_subprocess_boundary(self):
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Some.Movie.2020.mkv").write_bytes(b"fake")
            scan = run_cli(
                {
                    "command": "scan_folder",
                    "args": {"root_path": media_dir, "media_type": "movie"},
                    "db_path": self.db_path,
                }
            )
        self.assertTrue(scan["ok"], scan)
        self.assertEqual(scan["data"]["added"], 1)
        media_id = scan["data"]["added_media_ids"][0]

        favorite = run_cli(
            {"command": "toggle_favorite", "args": {"media_id": media_id}, "db_path": self.db_path}
        )
        self.assertTrue(favorite["ok"], favorite)
        self.assertEqual(favorite["data"]["favorite"], 1)

        rating = run_cli(
            {
                "command": "add_rating",
                "args": {"media_id": media_id, "overall": 8.5, "comment": "Pretty good"},
                "db_path": self.db_path,
            }
        )
        self.assertTrue(rating["ok"], rating)

        found = run_cli(
            {"command": "search", "args": {"query": "Some Movie"}, "db_path": self.db_path}
        )
        self.assertTrue(found["ok"], found)
        self.assertEqual(found["data"][0]["media_id"], media_id)

    def test_artwork_commands_derive_assets_and_cache_dirs_from_db_path(self):
        """add_artwork/generate_thumbnail need assets_dir/cache_dir, which
        main() derives from db_path rather than the client having to pass
        them — this is the one part of the CLI contract that isn't a plain
        1:1 passthrough, so it gets its own end-to-end check."""
        from PIL import Image

        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        # Need at least one real media row to attach artwork to.
        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Movie.mkv").write_bytes(b"fake")
            scan = run_cli(
                {"command": "scan_folder", "args": {"root_path": media_dir, "media_type": "movie"}, "db_path": self.db_path}
            )
        media_id = scan["data"]["added_media_ids"][0]

        with tempfile.TemporaryDirectory() as source_dir:
            image_path = Path(source_dir) / "poster.png"
            Image.new("RGB", (20, 20), (10, 20, 30)).save(image_path)

            artwork = run_cli(
                {
                    "command": "add_artwork",
                    "args": {"media_id": media_id, "artwork_type": "poster", "source_path": str(image_path)},
                    "db_path": self.db_path,
                }
            )
            self.assertTrue(artwork["ok"], artwork)
            copied_path = Path(artwork["data"]["path"])
            self.assertTrue(copied_path.exists())
            # Copied under <library_dir>/assets/covers/, not next to the db by accident.
            self.assertEqual(copied_path.parent.name, "covers")
            self.assertEqual(copied_path.parent.parent.name, "assets")
            self.assertEqual(copied_path.parent.parent.parent, Path(self.db_path).parent)

            thumbnail = run_cli(
                {
                    "command": "generate_thumbnail",
                    "args": {"source_path": str(copied_path), "max_size": 10},
                    "db_path": self.db_path,
                }
            )
            self.assertTrue(thumbnail["ok"], thumbnail)
            thumb_path = Path(thumbnail["data"])
            self.assertTrue(thumb_path.exists())

            # Same source, same size, through a second and fully separate
            # `python3 -m dorwy.cli` subprocess: must resolve to the exact
            # same cached file. This is the real regression check for the
            # per-process hash-randomization bug the digest logic used to
            # have — a same-process test can't see that bug at all.
            thumbnail_again = run_cli(
                {
                    "command": "generate_thumbnail",
                    "args": {"source_path": str(copied_path), "max_size": 10},
                    "db_path": self.db_path,
                }
            )
            self.assertTrue(thumbnail_again["ok"], thumbnail_again)
            self.assertEqual(thumbnail_again["data"], thumbnail["data"])

            batch = run_cli(
                {
                    "command": "generate_thumbnails_batch",
                    "args": {"source_paths": [str(copied_path)], "max_size": 10},
                    "db_path": self.db_path,
                }
            )
            self.assertTrue(batch["ok"], batch)
            self.assertEqual(batch["data"][str(copied_path)], thumbnail["data"])
            self.assertEqual(thumb_path.parent.name, "thumbnails")
            self.assertEqual(thumb_path.parent.parent.name, "cache")

    def test_knowledge_engine_flow_through_the_real_subprocess(self):
        """One round trip through notes/journal/quotes/export together —
        the individual commands are unit-tested elsewhere, this checks
        they actually work through cli.py's real dispatch, not just the
        service functions directly."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Movie.mkv").write_bytes(b"fake")
            scan = run_cli(
                {"command": "scan_folder", "args": {"root_path": media_dir, "media_type": "movie"}, "db_path": self.db_path}
            )
        media_id = scan["data"]["added_media_ids"][0]

        note = run_cli(
            {"command": "add_note", "args": {"media_id": media_id, "markdown_content": "First watch"}, "db_path": self.db_path}
        )
        self.assertTrue(note["ok"], note)
        edited = run_cli(
            {
                "command": "edit_note",
                "args": {"note_id": note["data"]["id"], "markdown_content": "First watch, revised"},
                "db_path": self.db_path,
            }
        )
        self.assertTrue(edited["ok"], edited)
        self.assertEqual(edited["data"]["markdown_content"], "First watch, revised")

        journal = run_cli(
            {
                "command": "add_journal_entry",
                "args": {"media_id": media_id, "content": "Watched this during university."},
                "db_path": self.db_path,
            }
        )
        self.assertTrue(journal["ok"], journal)

        quote = run_cli(
            {
                "command": "add_quote",
                "args": {"media_id": media_id, "quote_text": "There is no spoon.", "speaker": "Spoon Boy"},
                "db_path": self.db_path,
            }
        )
        self.assertTrue(quote["ok"], quote)

        exported = run_cli(
            {"command": "export_media_knowledge", "args": {"media_id": media_id, "format": "markdown"}, "db_path": self.db_path}
        )
        self.assertTrue(exported["ok"], exported)
        self.assertIn("First watch, revised", exported["data"])
        self.assertIn("Watched this during university.", exported["data"])
        self.assertIn("There is no spoon.", exported["data"])

    def test_history_and_memory_engine_flow_through_the_real_subprocess(self):
        """Snapshots + notifications (Part 8), exercised through cli.py's
        real dispatch: a scan should notify, marking a media item
        completed should auto-snapshot, and a big rating swing should
        auto-snapshot too — all via the exact JSON contract the Rust
        shell uses."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Weathering.With.You.2019.mkv").write_bytes(b"fake")
            scan = run_cli(
                {"command": "scan_folder", "args": {"root_path": media_dir, "media_type": "movie"}, "db_path": self.db_path}
            )
        self.assertTrue(scan["ok"], scan)
        media_id = scan["data"]["added_media_ids"][0]

        # The scan itself should have produced at least an "import_finished"
        # notification (Part 8: NOTIFICATION CATEGORIES).
        feed = run_cli({"command": "list_notifications", "args": {}, "db_path": self.db_path})
        self.assertTrue(feed["ok"], feed)
        categories = {n["category"] for n in feed["data"]}
        self.assertIn("import_finished", categories)

        unread = run_cli({"command": "count_unread_notifications", "args": {}, "db_path": self.db_path})
        self.assertGreaterEqual(unread["data"], 1)

        # A small rating shouldn't trigger an automatic snapshot...
        run_cli(
            {"command": "add_rating", "args": {"media_id": media_id, "overall": 6.0}, "db_path": self.db_path}
        )
        after_small_change = run_cli(
            {"command": "list_snapshots", "args": {"media_id": media_id}, "db_path": self.db_path}
        )
        self.assertEqual(after_small_change["data"], [])

        # ...but a two-point-or-more swing should (Part 8: SNAPSHOT TYPES).
        run_cli(
            {"command": "add_rating", "args": {"media_id": media_id, "overall": 9.5}, "db_path": self.db_path}
        )
        after_big_change = run_cli(
            {"command": "list_snapshots", "args": {"media_id": media_id}, "db_path": self.db_path}
        )
        self.assertTrue(after_big_change["ok"], after_big_change)
        self.assertEqual(len(after_big_change["data"]), 1)
        self.assertEqual(after_big_change["data"][0]["trigger"], "major_rating_change")

        # Completing the item should snapshot again, manually snapshotting
        # should work too, and the two should be comparable.
        run_cli({"command": "set_completed", "args": {"media_id": media_id, "completed": True}, "db_path": self.db_path})
        manual = run_cli(
            {
                "command": "create_snapshot",
                "args": {"media_id": media_id, "label": "One year later"},
                "db_path": self.db_path,
            }
        )
        self.assertTrue(manual["ok"], manual)

        snapshots_list = run_cli(
            {"command": "list_snapshots", "args": {"media_id": media_id}, "db_path": self.db_path}
        )
        self.assertEqual(len(snapshots_list["data"]), 3)

        compare = run_cli(
            {
                "command": "compare_snapshots",
                "args": {
                    "snapshot_id_a": snapshots_list["data"][-1]["id"],
                    "snapshot_id_b": manual["data"]["id"],
                },
                "db_path": self.db_path,
            }
        )
        self.assertTrue(compare["ok"], compare)
        self.assertIn("rating_overall", compare["data"])

        # Quiet mode and preferences round-trip.
        quiet = run_cli(
            {"command": "set_quiet_mode", "args": {"enabled": True}, "db_path": self.db_path}
        )
        self.assertTrue(quiet["ok"], quiet)
        self.assertTrue(quiet["data"]["enabled"])

        pref = run_cli(
            {
                "command": "set_notification_preference",
                "args": {"category": "bookmarks", "enabled": False},
                "db_path": self.db_path,
            }
        )
        self.assertTrue(pref["ok"], pref)
        self.assertFalse(pref["data"]["bookmarks"])

        mark_all = run_cli({"command": "mark_all_notifications_read", "args": {}, "db_path": self.db_path})
        self.assertTrue(mark_all["ok"], mark_all)
        unread_after = run_cli({"command": "count_unread_notifications", "args": {}, "db_path": self.db_path})
        self.assertEqual(unread_after["data"], 0)

    def test_automation_engine_flow_through_the_real_subprocess(self):
        """Part 9: a rule created through the real CLI contract should
        actually fire when the matching real-world action happens
        through that same contract — not just when calling
        dispatch_event directly in-process."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Nausicaa.1984.mkv").write_bytes(b"fake")
            scan = run_cli(
                {"command": "scan_folder", "args": {"root_path": media_dir, "media_type": "movie"}, "db_path": self.db_path}
            )
        self.assertTrue(scan["ok"], scan)
        media_id = scan["data"]["added_media_ids"][0]

        rule = run_cli(
            {
                "command": "create_automation_rule",
                "args": {
                    "name": "Auto-pin favorites",
                    "trigger": "favorited",
                    "actions": [{"type": "set_pinned", "value": True}],
                },
                "db_path": self.db_path,
            }
        )
        self.assertTrue(rule["ok"], rule)

        # Dry-run first (Part 9: RULE TESTING) — must not touch anything.
        test_result = run_cli(
            {
                "command": "test_automation_rule",
                "args": {"rule_id": rule["data"]["id"], "media_id": media_id},
                "db_path": self.db_path,
            }
        )
        self.assertTrue(test_result["ok"], test_result)
        self.assertTrue(test_result["data"]["would_match"])
        unchanged = run_cli({"command": "get_media", "args": {"media_id": media_id}, "db_path": self.db_path})
        self.assertFalse(unchanged["data"]["pinned"])

        # The real thing: toggling favorite through the actual command
        # should cascade into the rule's action.
        toggled = run_cli(
            {"command": "toggle_favorite", "args": {"media_id": media_id}, "db_path": self.db_path}
        )
        self.assertTrue(toggled["ok"], toggled)
        self.assertTrue(toggled["data"]["favorite"])

        after = run_cli({"command": "get_media", "args": {"media_id": media_id}, "db_path": self.db_path})
        self.assertTrue(after["data"]["pinned"])

        runs = run_cli(
            {"command": "list_automation_rule_runs", "args": {"rule_id": rule["data"]["id"]}, "db_path": self.db_path}
        )
        self.assertTrue(runs["ok"], runs)
        self.assertEqual(len(runs["data"]), 1)
        self.assertEqual(runs["data"][0]["triggered_by"], "favorited")

        # A scheduled rule, run through run_due_scheduled_rules.
        scheduled = run_cli(
            {
                "command": "create_automation_rule",
                "args": {
                    "name": "Weekly journal nudge",
                    "trigger": "schedule",
                    "trigger_config": {"frequency": "weekly"},
                    "actions": [{"type": "create_notification", "title": "Time to reflect"}],
                },
                "db_path": self.db_path,
            }
        )
        self.assertTrue(scheduled["ok"], scheduled)
        due_run = run_cli({"command": "run_due_scheduled_rules", "args": {}, "db_path": self.db_path})
        self.assertTrue(due_run["ok"], due_run)
        self.assertEqual(len(due_run["data"]), 1)

        notifications = run_cli({"command": "list_notifications", "args": {}, "db_path": self.db_path})
        self.assertTrue(any(n["title"] == "Time to reflect" for n in notifications["data"]))

    def test_command_palette_and_productivity_flow_through_the_real_subprocess(self):
        """Part 10: aliases, favorites, usage, shortcuts, bulk actions and
        undo/redo, all exercised through the real cli.py contract."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Perfect.Blue.1997.mkv").write_bytes(b"fake")
            (Path(media_dir) / "Millennium.Actress.2001.mkv").write_bytes(b"fake")
            scan = run_cli(
                {"command": "scan_folder", "args": {"root_path": media_dir, "media_type": "movie"}, "db_path": self.db_path}
            )
        self.assertTrue(scan["ok"], scan)
        media_ids = scan["data"]["added_media_ids"]

        # Aliases
        alias = run_cli(
            {"command": "add_command_alias", "args": {"alias": "fav", "command_id": "favorite_current_media"}, "db_path": self.db_path}
        )
        self.assertTrue(alias["ok"], alias)
        resolved = run_cli({"command": "resolve_command_alias", "args": {"alias": "fav"}, "db_path": self.db_path})
        self.assertEqual(resolved["data"], "favorite_current_media")

        # Usage tracking
        run_cli({"command": "record_command_execution", "args": {"command_id": "create_note"}, "db_path": self.db_path})
        run_cli({"command": "record_command_execution", "args": {"command_id": "create_note"}, "db_path": self.db_path})
        frequent = run_cli({"command": "list_frequent_commands", "args": {}, "db_path": self.db_path})
        self.assertEqual(frequent["data"][0]["command_id"], "create_note")
        self.assertEqual(frequent["data"][0]["use_count"], 2)

        # Shortcuts + conflict detection
        set_shortcut = run_cli(
            {"command": "set_shortcut", "args": {"action_id": "redo", "key_combo": "Ctrl+K"}, "db_path": self.db_path}
        )
        self.assertTrue(set_shortcut["ok"], set_shortcut)
        conflicts = run_cli({"command": "detect_shortcut_conflicts", "args": {}, "db_path": self.db_path})
        self.assertTrue(conflicts["ok"], conflicts)
        self.assertTrue(any("redo" in c["action_ids"] for c in conflicts["data"]))

        # Bulk actions
        bulk = run_cli(
            {"command": "bulk_add_tag", "args": {"media_ids": media_ids, "tag_name": "Satoshi Kon"}, "db_path": self.db_path}
        )
        self.assertTrue(bulk["ok"], bulk)
        self.assertEqual(sorted(bulk["data"]["succeeded"]), sorted(media_ids))

        # Undo/redo: toggling favorite through the real command should be undoable.
        toggled = run_cli({"command": "toggle_favorite", "args": {"media_id": media_ids[0]}, "db_path": self.db_path})
        self.assertTrue(toggled["data"]["favorite"])

        state = run_cli({"command": "get_undo_state", "args": {}, "db_path": self.db_path})
        self.assertTrue(state["data"]["can_undo"])

        undone = run_cli({"command": "undo", "args": {}, "db_path": self.db_path})
        self.assertTrue(undone["ok"], undone)
        self.assertTrue(undone["data"]["undone"])

        after_undo = run_cli({"command": "get_media", "args": {"media_id": media_ids[0]}, "db_path": self.db_path})
        self.assertFalse(after_undo["data"]["favorite"])

        redone = run_cli({"command": "redo", "args": {}, "db_path": self.db_path})
        self.assertTrue(redone["data"]["redone"])
        after_redo = run_cli({"command": "get_media", "args": {"media_id": media_ids[0]}, "db_path": self.db_path})
        self.assertTrue(after_redo["data"]["favorite"])

    def test_identity_and_knowledge_graph_flow_through_the_real_subprocess(self):
        """Part 11: UUIDs, aliases, wiki-link auto-resolution, backlinks,
        custom relationships, merging, and soft delete/restore."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Interstellar.2014.mkv").write_bytes(b"fake")
            scan = run_cli(
                {"command": "scan_folder", "args": {"root_path": media_dir, "media_type": "movie"}, "db_path": self.db_path}
            )
        media_id = scan["data"]["added_media_ids"][0]

        # Permanent identity
        uuid_result = run_cli({"command": "get_or_create_uuid", "args": {"entity_type": "media", "entity_id": media_id}, "db_path": self.db_path})
        self.assertTrue(uuid_result["ok"], uuid_result)
        resolved = run_cli({"command": "resolve_uuid", "args": {"uuid_value": uuid_result["data"]}, "db_path": self.db_path})
        self.assertEqual(resolved["data"], {"entity_type": "media", "entity_id": media_id})

        # A note that wiki-links to it should create a backlink automatically.
        note = run_cli(
            {"command": "add_note", "args": {"media_id": media_id, "markdown_content": "Rewatching [[Interstellar 2014]] tonight."}, "db_path": self.db_path}
        )
        self.assertTrue(note["ok"], note)
        backlinks = run_cli({"command": "list_backlinks", "args": {"target_type": "media", "target_id": media_id}, "db_path": self.db_path})
        self.assertTrue(any(b["source_type"] == "note" for b in backlinks["data"]))

        # A custom relationship.
        rel = run_cli(
            {
                "command": "add_relationship",
                "args": {"source_type": "media", "source_id": media_id, "target_type": "media", "target_id": media_id, "relationship_type": "self_ref"},
                "db_path": self.db_path,
            }
        )
        # Reserved-word rejection still passes through cleanly as an error envelope.
        self.assertTrue(rel["ok"], rel)

        # Trash and restore.
        trashed = run_cli({"command": "trash_media", "args": {"media_id": media_id}, "db_path": self.db_path})
        self.assertIsNotNone(trashed["data"]["trashed_at"])
        listing = run_cli({"command": "list_media", "args": {}, "db_path": self.db_path})
        self.assertNotIn(media_id, [m["id"] for m in listing["data"]])
        restored = run_cli({"command": "restore_media", "args": {"media_id": media_id}, "db_path": self.db_path})
        self.assertIsNone(restored["data"]["trashed_at"])

        # Rename.
        renamed = run_cli({"command": "rename_media", "args": {"media_id": media_id, "new_title": "Interstellar (Director's Cut)"}, "db_path": self.db_path})
        self.assertEqual(renamed["data"]["title"], "Interstellar (Director's Cut)")

    def test_insights_engine_flow_through_the_real_subprocess(self):
        """Part 12: media profile, rating trend, importance score,
        activity timeline, library/collection/tag insights, and report export."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Paprika.2006.mkv").write_bytes(b"fake")
            scan = run_cli(
                {"command": "scan_folder", "args": {"root_path": media_dir, "media_type": "movie"}, "db_path": self.db_path}
            )
        media_id = scan["data"]["added_media_ids"][0]

        run_cli({"command": "set_favorite", "args": {"media_id": media_id, "value": True}, "db_path": self.db_path})
        run_cli({"command": "add_rating", "args": {"media_id": media_id, "overall": 9}, "db_path": self.db_path})
        run_cli(
            {
                "command": "record_watch_session",
                "args": {"media_id": media_id, "started_at": "2024-01-01T10:00:00", "finished_at": "2024-01-01T11:30:00", "completion_percentage": 100},
                "db_path": self.db_path,
            }
        )
        # `completed` is primary data the user (or an explicit action) sets —
        # a 100%-completion session alone doesn't guess at it (Part 12's own
        # "Nothing should be guessed" philosophy), so mark it explicitly.
        run_cli({"command": "set_completed", "args": {"media_id": media_id, "completed": True}, "db_path": self.db_path})

        profile = run_cli({"command": "get_media_profile", "args": {"media_id": media_id}, "db_path": self.db_path})
        self.assertTrue(profile["ok"], profile)
        self.assertEqual(profile["data"]["watch_count"], 1)
        self.assertEqual(profile["data"]["completion_status"], "completed")

        trend = run_cli({"command": "get_rating_trend", "args": {"media_id": media_id}, "db_path": self.db_path})
        self.assertEqual(len(trend["data"]), 1)

        score = run_cli({"command": "get_personal_importance_score", "args": {"media_id": media_id}, "db_path": self.db_path})
        self.assertTrue(score["ok"], score)
        self.assertGreater(score["data"]["score"], 0)

        disabled = run_cli({"command": "set_personal_importance_enabled", "args": {"enabled": False}, "db_path": self.db_path})
        self.assertTrue(disabled["ok"], disabled)
        score_after_disable = run_cli({"command": "get_personal_importance_score", "args": {"media_id": media_id}, "db_path": self.db_path})
        self.assertIsNone(score_after_disable["data"])

        timeline = run_cli({"command": "get_activity_timeline", "args": {}, "db_path": self.db_path})
        self.assertTrue(timeline["ok"], timeline)

        library_insights = run_cli({"command": "get_library_insights", "args": {}, "db_path": self.db_path})
        self.assertEqual(library_insights["data"]["total_media"], 1)

        collection = run_cli({"command": "create_collection", "args": {"name": "Favorites"}, "db_path": self.db_path})
        run_cli(
            {
                "command": "add_media_to_collection",
                "args": {"media_id": media_id, "collection_id": collection["data"]["id"]},
                "db_path": self.db_path,
            }
        )
        collection_insights = run_cli(
            {"command": "get_collection_insights", "args": {"collection_id": collection["data"]["id"]}, "db_path": self.db_path}
        )
        self.assertEqual(collection_insights["data"]["media_count"], 1)

        tag = run_cli({"command": "tag_media", "args": {"media_id": media_id, "tag_name": "Surreal"}, "db_path": self.db_path})
        tag_insights = run_cli({"command": "get_tag_insights", "args": {"tag_id": tag["data"]["id"]}, "db_path": self.db_path})
        self.assertEqual(tag_insights["data"]["usage_count"], 1)

        report = run_cli(
            {"command": "export_insights_report", "args": {"scope": "media_profile", "target_id": media_id, "format": "markdown"}, "db_path": self.db_path}
        )
        self.assertIn("Paprika", report["data"])

    def test_job_system_flow_through_the_real_subprocess(self):
        """Part 13: create/run/pause/resume/cancel/retry a job, resource
        usage, cache breakdown, database maintenance, and backup/restore
        — all through the real cli.py contract, including the dynamic
        path-injected commands wired up in main()."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        # A maintenance job runs synchronously start-to-finish in one call.
        created = run_cli(
            {"command": "create_job", "args": {"job_type": "integrity_check", "category": "maintenance"}, "db_path": self.db_path}
        )
        self.assertTrue(created["ok"], created)
        job_id = created["data"]["id"]

        ran = run_cli({"command": "run_job", "args": {"job_id": job_id}, "db_path": self.db_path})
        self.assertTrue(ran["ok"], ran)
        self.assertEqual(ran["data"]["status"], "completed")
        self.assertTrue(ran["data"]["result"]["ok"])

        logs = run_cli({"command": "list_job_logs", "args": {"job_id": job_id}, "db_path": self.db_path})
        self.assertTrue(any("completed" in entry["message"].lower() for entry in logs["data"]))

        # Job controls: create a fresh pending job and exercise pause/resume/cancel.
        pending = run_cli(
            {"command": "create_job", "args": {"job_type": "verify_media_files", "category": "maintenance"}, "db_path": self.db_path}
        )
        pending_id = pending["data"]["id"]
        paused = run_cli({"command": "pause_job", "args": {"job_id": pending_id}, "db_path": self.db_path})
        self.assertEqual(paused["data"]["status"], "paused")
        resumed = run_cli({"command": "resume_job", "args": {"job_id": pending_id}, "db_path": self.db_path})
        self.assertEqual(resumed["data"]["status"], "pending")
        cancelled = run_cli({"command": "cancel_job", "args": {"job_id": pending_id}, "db_path": self.db_path})
        self.assertEqual(cancelled["data"]["status"], "cancelled")

        # A folder scan wrapped as a job, exercised through run_job's real
        # path-injected db_path/cache_dir/backups_dir wiring.
        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Paprika.mkv").write_bytes(b"fake")
            scan_job = run_cli(
                {
                    "command": "create_job",
                    "args": {"job_type": "library_scan", "category": "import", "payload": {"root_path": media_dir, "media_type": "movie"}},
                    "db_path": self.db_path,
                }
            )
            scan_result = run_cli({"command": "run_job", "args": {"job_id": scan_job["data"]["id"]}, "db_path": self.db_path})
        self.assertEqual(scan_result["data"]["status"], "completed")
        self.assertEqual(scan_result["data"]["result"]["added"], 1)

        # Resource usage, cache breakdown, and limits.
        usage = run_cli({"command": "get_resource_usage", "args": {}, "db_path": self.db_path})
        self.assertTrue(usage["ok"], usage)
        self.assertIsNone(usage["data"]["cpu_percent"])

        cache = run_cli({"command": "get_cache_breakdown", "args": {}, "db_path": self.db_path})
        self.assertTrue(cache["ok"], cache)

        limits = run_cli({"command": "get_resource_limits", "args": {}, "db_path": self.db_path})
        self.assertIn("max_concurrent_jobs", limits["data"])
        set_limit = run_cli(
            {"command": "set_resource_limit", "args": {"key": "max_concurrent_jobs", "value": "4"}, "db_path": self.db_path}
        )
        self.assertEqual(set_limit["data"]["max_concurrent_jobs"], "4")

        # Backup, list, and restore through the dynamic path-injected commands.
        backup = run_cli({"command": "create_backup", "args": {}, "db_path": self.db_path})
        self.assertTrue(backup["ok"], backup)
        backup_path = backup["data"]["backup_path"]

        listed = run_cli({"command": "list_backups", "args": {}, "db_path": self.db_path})
        self.assertTrue(any(entry["path"] == backup_path for entry in listed["data"]))

        restored = run_cli({"command": "restore_backup", "args": {"backup_path": backup_path}, "db_path": self.db_path})
        self.assertTrue(restored["ok"], restored)
        self.assertEqual(restored["data"]["restored_to"], self.db_path)

        # After a restore, the library should still be fully usable —
        # a fresh subprocess call re-opens db_path from scratch.
        still_works = run_cli({"command": "list_media", "args": {}, "db_path": self.db_path})
        self.assertTrue(still_works["ok"], still_works)

    def test_health_center_flow_through_the_real_subprocess(self):
        """Part 14: full health check (via the dynamic path-injected
        command), score, history, maintenance profiles, backup
        validation, and report export — through the real cli.py
        contract."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        checked = run_cli({"command": "run_health_check", "args": {}, "db_path": self.db_path})
        self.assertTrue(checked["ok"], checked)
        self.assertIn("score_label", checked["data"])
        self.assertEqual(len(checked["data"]["checks"]), 27)

        score = run_cli({"command": "get_health_score", "args": {}, "db_path": self.db_path})
        self.assertTrue(score["ok"], score)
        self.assertNotIn("checks", score["data"])

        history = run_cli({"command": "list_health_history", "args": {}, "db_path": self.db_path})
        self.assertEqual(len(history["data"]), 2)  # run_health_check + get_health_score both logged a run

        entry = run_cli(
            {"command": "get_health_history_entry", "args": {"run_id": history["data"][0]["id"]}, "db_path": self.db_path}
        )
        self.assertTrue(entry["ok"], entry)

        profile = run_cli({"command": "get_maintenance_profile", "args": {}, "db_path": self.db_path})
        self.assertEqual(profile["data"]["profile"], "balanced")

        updated = run_cli({"command": "set_maintenance_profile", "args": {"profile": "power_user"}, "db_path": self.db_path})
        self.assertEqual(updated["data"]["health_check_schedule"], "daily")

        # Backup + validation, through the dynamic path-injected commands.
        backup = run_cli({"command": "create_backup", "args": {}, "db_path": self.db_path})
        validated = run_cli(
            {"command": "validate_backup", "args": {"backup_path": backup["data"]["backup_path"]}, "db_path": self.db_path}
        )
        self.assertTrue(validated["ok"], validated)
        self.assertTrue(validated["data"]["ok"])

        report = run_cli({"command": "export_health_report", "args": {"format": "markdown"}, "db_path": self.db_path})
        self.assertIn("Dorwy Health Report", report["data"])

    def test_plugin_lifecycle_flow_through_the_real_subprocess(self):
        """Part 15: install -> grant permissions -> enable -> register a
        capability -> trigger a real event -> the plugin's event log
        actually reflects it, all through the real CLI contract."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        manifest = {
            "id": "com.example.test-plugin",
            "name": "Test Plugin",
            "version": "1.0.0",
            "sdk_version": "1.0",
            "capabilities": ["command_palette_command"],
            "permissions": ["register_commands"],
            "subscribes_to": ["media_imported", "favorited"],
        }
        installed = run_cli({"command": "install_plugin", "args": {"manifest": manifest}, "db_path": self.db_path})
        self.assertTrue(installed["ok"], installed)
        self.assertEqual(installed["data"]["state"], "installed")

        # Enabling before granting the requested permission must fail.
        premature = run_cli(
            {"command": "enable_plugin", "args": {"plugin_id": "com.example.test-plugin"}, "db_path": self.db_path}
        )
        self.assertFalse(premature["ok"], premature)

        granted = run_cli(
            {
                "command": "grant_plugin_permission",
                "args": {"plugin_id": "com.example.test-plugin", "permission": "register_commands"},
                "db_path": self.db_path,
            }
        )
        self.assertTrue(granted["ok"], granted)

        enabled = run_cli(
            {"command": "enable_plugin", "args": {"plugin_id": "com.example.test-plugin"}, "db_path": self.db_path}
        )
        self.assertTrue(enabled["ok"], enabled)
        self.assertEqual(enabled["data"]["state"], "enabled")

        registered = run_cli(
            {
                "command": "register_plugin_capability",
                "args": {
                    "plugin_id": "com.example.test-plugin",
                    "capability_type": "command_palette_command",
                    "capability_key": "say_hello",
                    "config": {"label": "Say Hello"},
                },
                "db_path": self.db_path,
            }
        )
        self.assertTrue(registered["ok"], registered)

        commands_list = run_cli({"command": "list_plugin_commands", "args": {}, "db_path": self.db_path})
        self.assertEqual(len(commands_list["data"]), 1)
        self.assertEqual(commands_list["data"][0]["config"]["label"], "Say Hello")

        # The real thing: a genuine top-level action (favoriting media)
        # should reach the plugin's event log via the exact same
        # dispatch point automation rules use — not a direct call to
        # dispatch_plugin_event.
        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Ponyo.2008.mkv").write_bytes(b"fake")
            scan = run_cli(
                {"command": "scan_folder", "args": {"root_path": media_dir, "media_type": "movie"}, "db_path": self.db_path}
            )
        media_id = scan["data"]["added_media_ids"][0]

        toggled = run_cli(
            {"command": "toggle_favorite", "args": {"media_id": media_id}, "db_path": self.db_path}
        )
        self.assertTrue(toggled["data"]["favorite"])

        event_log = run_cli(
            {
                "command": "list_plugin_event_log",
                "args": {"plugin_id": "com.example.test-plugin"},
                "db_path": self.db_path,
            }
        )
        self.assertTrue(event_log["ok"], event_log)
        event_names = {row["event_name"] for row in event_log["data"]}
        # media_imported (from the scan) and favorited (from toggle_favorite)
        # were both subscribed to; rating_changed etc. were not.
        self.assertEqual(event_names, {"media_imported", "favorited"})

        # Errors past the threshold auto-disable the plugin and raise a notification.
        for i in range(5):
            err = run_cli(
                {
                    "command": "log_plugin_error",
                    "args": {"plugin_id": "com.example.test-plugin", "message": f"boom {i}"},
                    "db_path": self.db_path,
                }
            )
        self.assertTrue(err["data"]["auto_disabled"])
        after = run_cli({"command": "get_plugin", "args": {"plugin_id": "com.example.test-plugin"}, "db_path": self.db_path})
        self.assertEqual(after["data"]["state"], "disabled")
        notifications = run_cli({"command": "list_notifications", "args": {}, "db_path": self.db_path})
        self.assertTrue(any("Test Plugin" in n["title"] for n in notifications["data"]))

    def test_plugin_runtime_actually_executes_through_the_real_subprocess(self):
        """Part 15: same flow as the lifecycle test above, but this
        plugin has a real `entry_point` — verifies `_dispatch_event`'s
        `_PLUGINS_DIR` global and `run_plugin_command` both work when
        invoked exactly the way the Rust layer actually invokes them:
        a fresh `python3 -m dorwy.cli` process per call, not a direct
        Python function call within the test process itself."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        plugin_id = "com.example.runtime-subprocess-test"
        manifest = {
            "id": plugin_id,
            "name": "Runtime Subprocess Test",
            "version": "1.0.0",
            "sdk_version": "1.0",
            "capabilities": ["timeline_event", "command_palette_command"],
            "permissions": ["create_timeline_events", "register_commands"],
            "subscribes_to": ["media_imported"],
            "entry_point": "main.py",
        }
        run_cli({"command": "install_plugin", "args": {"manifest": manifest}, "db_path": self.db_path})
        for permission in manifest["permissions"]:
            run_cli(
                {
                    "command": "grant_plugin_permission",
                    "args": {"plugin_id": plugin_id, "permission": permission},
                    "db_path": self.db_path,
                }
            )
        run_cli({"command": "enable_plugin", "args": {"plugin_id": plugin_id}, "db_path": self.db_path})

        # Plugin code has to physically exist under db_path's own
        # library_dir/plugins/<id>/ — exactly where cli.py's main()
        # derives plugins_dir from db_path, same as assets_dir/cache_dir.
        plugin_dir = Path(self.db_path).parent / "plugins" / plugin_id
        plugin_dir.mkdir(parents=True)
        (plugin_dir / "main.py").write_text(
            textwrap.dedent(
                """
                import json, sys
                request = json.loads(sys.stdin.read())
                actions = []
                media_id = request["payload"].get("media_id")
                if request["event"] == "media_imported" and media_id:
                    actions.append({
                        "type": "create_timeline_event", "media_id": media_id, "event_type": "greeting",
                    })
                elif request["event"].startswith("command:"):
                    actions.append({"type": "set_plugin_data", "key": "last_command", "value": request["event"]})
                json.dump({"actions": actions}, sys.stdout)
                """
            ),
            encoding="utf-8",
        )

        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Nausicaa.1984.mkv").write_bytes(b"fake")
            scan = run_cli(
                {"command": "scan_folder", "args": {"root_path": media_dir, "media_type": "movie"}, "db_path": self.db_path}
            )
        media_id = scan["data"]["added_media_ids"][0]

        # The scan above should have triggered the plugin for real — a
        # genuine timeline event, not just an event-log row.
        timeline = run_cli({"command": "list_timeline", "args": {"media_id": media_id}, "db_path": self.db_path})
        event_types = [event["event_type"] for event in timeline["data"]]
        self.assertIn(f"plugin:{plugin_id}:greeting", event_types)

        # A direct command invocation goes through the same runtime.
        command_result = run_cli(
            {
                "command": "run_plugin_command",
                "args": {"plugin_id": plugin_id, "capability_key": "say_hello", "payload": {}},
                "db_path": self.db_path,
            }
        )
        self.assertTrue(command_result["ok"], command_result)
        self.assertTrue(command_result["data"]["ran"])
        stored = run_cli(
            {"command": "get_plugin_data", "args": {"plugin_id": plugin_id, "key": "last_command"}, "db_path": self.db_path}
        )
        self.assertEqual(stored["data"], "command:say_hello")

    def test_portability_export_and_import_flow_through_the_real_subprocess(self):
        """Part 15: export a package from one library and import it
        into a second, entirely separate library, through the real CLI
        contract (two different db_path values, exactly like importing
        across two real installations)."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})
        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Howls.Moving.Castle.2004.mkv").write_bytes(b"fake")
            scan = run_cli(
                {"command": "scan_folder", "args": {"root_path": media_dir, "media_type": "movie"}, "db_path": self.db_path}
            )
        media_id = scan["data"]["added_media_ids"][0]
        run_cli(
            {
                "command": "add_note",
                "args": {"media_id": media_id, "markdown_content": "Sophie's hair."},
                "db_path": self.db_path,
            }
        )

        with tempfile.TemporaryDirectory() as export_dir:
            package_path = str(Path(export_dir) / "library.json")
            exported = run_cli(
                {
                    "command": "export_package_to_file",
                    "args": {"destination_path": package_path, "compressed": False},
                    "db_path": self.db_path,
                }
            )
            self.assertTrue(exported["ok"], exported)
            self.assertEqual(exported["data"]["media_count"], 1)

            other_tmp = tempfile.TemporaryDirectory()
            other_db_path = str(Path(other_tmp.name) / "library.db")
            run_cli({"command": "init_library", "args": {}, "db_path": other_db_path})

            preview = run_cli(
                {"command": "preview_import", "args": {"package_path": package_path}, "db_path": other_db_path}
            )
            self.assertTrue(preview["ok"], preview)
            self.assertEqual(preview["data"]["media_created"], 1)

            imported = run_cli(
                {"command": "import_package", "args": {"package_path": package_path}, "db_path": other_db_path}
            )
            self.assertTrue(imported["ok"], imported)
            self.assertEqual(imported["data"]["media_created"], 1)

            other_media = run_cli({"command": "list_media", "args": {"limit": 10}, "db_path": other_db_path})
            original = run_cli({"command": "get_media", "args": {"media_id": media_id}, "db_path": self.db_path})
            self.assertEqual(other_media["data"][0]["title"], original["data"]["title"])

            runs = run_cli({"command": "list_portability_import_runs", "args": {}, "db_path": other_db_path})
            self.assertEqual(len(runs["data"]), 1)

            other_tmp.cleanup()

    def test_uncaught_exception_at_the_cli_boundary_is_logged(self):
        """Part 16: LOG VIEWER — a real failure through the real
        subprocess boundary should show up in the general log, not
        just in the JSON error envelope the Rust side sees."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})
        failed = run_cli({"command": "enable_plugin", "args": {"plugin_id": "no.such.plugin"}, "db_path": self.db_path})
        self.assertFalse(failed["ok"])

        logged = run_cli({"command": "list_logs", "args": {"level": "error"}, "db_path": self.db_path})
        self.assertTrue(logged["ok"], logged)
        self.assertEqual(len(logged["data"]), 1)
        self.assertEqual(logged["data"][0]["component"], "cli:enable_plugin")

    def test_diagnostics_and_safe_mode_flow_through_the_real_subprocess(self):
        """Part 16: run the Diagnostics Center, a benchmark, and toggle
        Safe Mode through the real CLI contract — the same interface
        `python_bridge.rs` actually calls."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})
        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Paprika.2006.mkv").write_bytes(b"fake")
            run_cli({"command": "scan_folder", "args": {"root_path": media_dir, "media_type": "movie"}, "db_path": self.db_path})

        report = run_cli({"command": "run_diagnostics", "args": {}, "db_path": self.db_path})
        self.assertTrue(report["ok"], report)
        self.assertEqual(set(report["data"]["results"]), {"database", "search", "plugins", "themes", "workspaces", "automation", "health"})

        history = run_cli({"command": "list_recovery_history", "args": {}, "db_path": self.db_path})
        self.assertEqual(len(history["data"]), 1)

        benchmark = run_cli({"command": "benchmark_search", "args": {"query": "paprika", "iterations": 2}, "db_path": self.db_path})
        self.assertTrue(benchmark["ok"], benchmark)
        self.assertEqual(benchmark["data"]["iterations"], 2)

        snapshot = run_cli({"command": "generate_diagnostic_snapshot", "args": {}, "db_path": self.db_path})
        self.assertTrue(snapshot["ok"], snapshot)
        self.assertEqual(snapshot["data"]["application_version"], "0.1.0")

        # Safe Mode: enable it, confirm a job creation is refused, disable it again.
        enabled = run_cli({"command": "enable_safe_mode", "args": {}, "db_path": self.db_path})
        self.assertTrue(enabled["data"]["safe_mode_enabled"])

        blocked = run_cli({"command": "create_job", "args": {"job_type": "rebuild_search_index", "category": "maintenance"}, "db_path": self.db_path})
        self.assertFalse(blocked["ok"])

        repaired = run_cli({"command": "run_repair", "args": {"repair_name": "optimize_database"}, "db_path": self.db_path})
        self.assertTrue(repaired["ok"], repaired)

        disabled = run_cli({"command": "disable_safe_mode", "args": {}, "db_path": self.db_path})
        self.assertFalse(disabled["data"]["safe_mode_enabled"])

        allowed = run_cli({"command": "create_job", "args": {"job_type": "rebuild_search_index", "category": "maintenance"}, "db_path": self.db_path})
        self.assertTrue(allowed["ok"], allowed)

    def test_migration_and_compatibility_flow_through_the_real_subprocess(self):
        """Part 17: version info, migration preview/report, plugin
        compatibility, and export-format versioning through the real
        CLI contract."""
        run_cli({"command": "init_library", "args": {}, "db_path": self.db_path})

        version_info = run_cli({"command": "get_version_info", "args": {}, "db_path": self.db_path})
        self.assertTrue(version_info["ok"], version_info)
        self.assertEqual(version_info["data"]["application_version"], "0.1.0")

        preview = run_cli({"command": "preview_migration", "args": {}, "db_path": self.db_path})
        self.assertTrue(preview["ok"], preview)
        self.assertTrue(preview["data"]["up_to_date"])

        report = run_cli({"command": "run_migration_with_backup", "args": {}, "db_path": self.db_path})
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["data"]["actions_performed"], [])

        reports = run_cli({"command": "list_migration_reports", "args": {}, "db_path": self.db_path})
        self.assertEqual(len(reports["data"]), 1)

        rollback = run_cli({"command": "explain_rollback", "args": {}, "db_path": self.db_path})
        self.assertFalse(rollback["data"]["rollback_supported"])

        compat = run_cli(
            {
                "command": "check_plugin_compatibility",
                "args": {"manifest": {"min_dorwy_version": "99.0.0"}},
                "db_path": self.db_path,
            }
        )
        self.assertEqual(len(compat["data"]), 1)

        with tempfile.TemporaryDirectory() as export_dir:
            package_path = str(Path(export_dir) / "export.json")
            exported = run_cli(
                {
                    "command": "export_package_to_file",
                    "args": {"destination_path": package_path, "compressed": False},
                    "db_path": self.db_path,
                }
            )
            self.assertTrue(exported["ok"], exported)
            with open(package_path) as f:
                package = json.load(f)
            self.assertEqual(package["dorwy_version"], "0.1.0")
            self.assertIn("schema_version", package)


if __name__ == "__main__":
    unittest.main()
