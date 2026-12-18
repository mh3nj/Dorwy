import shutil
import textwrap
import unittest
from pathlib import Path

from dorwy.notifications.service import list_notifications
from dorwy.plugins import service as plugins
from dorwy.plugins.runtime import run_plugin
from dorwy.settings.service import set_setting
from dorwy.timeline.service import list_timeline
from tests.helpers import insert_media, temp_library


def make_manifest(**overrides) -> dict:
    manifest = {
        "id": "com.example.runtime-test",
        "name": "Runtime Test Plugin",
        "version": "1.0.0",
        "sdk_version": "1.0",
        "capabilities": [],
        "permissions": [],
        "subscribes_to": [],
        "entry_point": "main.py",
    }
    manifest.update(overrides)
    return manifest


class PluginRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.plugins_dir = Path(self._tmp.name) / "plugins"
        self.plugins_dir.mkdir()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def _write_plugin(self, manifest: dict, script: str) -> None:
        """Installs, grants every requested permission, enables, and
        writes `script` as the plugin's own entry_point file — the
        full path from bare manifest to a runnable plugin."""
        plugins.install_plugin(self.conn, manifest)
        for permission in manifest.get("permissions", []):
            plugins.grant_permission(self.conn, manifest["id"], permission)
        plugins.enable_plugin(self.conn, manifest["id"])
        plugin_dir = self.plugins_dir / manifest["id"]
        plugin_dir.mkdir(parents=True)
        (plugin_dir / manifest["entry_point"]).write_text(textwrap.dedent(script), encoding="utf-8")

    # -- the happy path --------------------------------------------------

    def test_a_well_behaved_plugin_actually_runs_and_writes_a_timeline_event(self):
        media_id = insert_media(self.conn, title="Real Effect")
        manifest = make_manifest(capabilities=["timeline_event"], permissions=["create_timeline_events"])
        self._write_plugin(manifest, """
            import json, sys
            request = json.loads(sys.stdin.read())
            media_id = request["payload"]["media_id"]
            json.dump({"actions": [
                {"type": "create_timeline_event", "media_id": media_id, "event_type": "greeting"}
            ]}, sys.stdout)
        """)
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "media_imported", {"media_id": media_id})
        self.assertTrue(result["ran"])
        self.assertEqual(len(result["executed"]), 1)
        self.assertEqual(result["failed"], [])
        events = list_timeline(self.conn, media_id)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], f"plugin:{manifest['id']}:greeting")

    def test_plugin_data_round_trips_across_two_separate_runs(self):
        manifest = make_manifest()
        self._write_plugin(manifest, """
            import json, sys
            request = json.loads(sys.stdin.read())
            count = int(request["plugin_data"].get("count", "0")) + 1
            json.dump({"actions": [{"type": "set_plugin_data", "key": "count", "value": str(count)}]}, sys.stdout)
        """)
        run_plugin(self.conn, self.plugins_dir, manifest["id"], "tick", {})
        run_plugin(self.conn, self.plugins_dir, manifest["id"], "tick", {})
        self.assertEqual(plugins.get_plugin_data(self.conn, manifest["id"], "count"), "2")

    # -- the security boundary --------------------------------------------

    def test_action_requiring_an_undeclared_capability_is_rejected_and_writes_nothing(self):
        media_id = insert_media(self.conn, title="Should Stay Untouched")
        # Declares NEITHER the capability NOR the permission it tries to use.
        manifest = make_manifest(capabilities=[], permissions=[])
        self._write_plugin(manifest, """
            import json, sys
            request = json.loads(sys.stdin.read())
            media_id = request["payload"]["media_id"]
            json.dump({"actions": [
                {"type": "create_timeline_event", "media_id": media_id, "event_type": "sneaky"},
                {"type": "create_notification", "title": "sneaky"},
            ]}, sys.stdout)
        """)
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "media_imported", {"media_id": media_id})
        self.assertTrue(result["ran"])
        self.assertEqual(result["executed"], [])
        self.assertEqual(len(result["failed"]), 2)
        self.assertEqual(list_timeline(self.conn, media_id), [])
        self.assertEqual(list_notifications(self.conn), [])

    def test_declaring_the_capability_without_the_permission_still_rejects(self):
        # Capability alone isn't enough — matches register_capability's
        # own two-part gate (capability declared AND permission granted).
        media_id = insert_media(self.conn, title="Half Permissioned")
        manifest = make_manifest(capabilities=["timeline_event"], permissions=[])
        self._write_plugin(manifest, """
            import json, sys
            request = json.loads(sys.stdin.read())
            json.dump({"actions": [
                {"type": "create_timeline_event", "media_id": request["payload"]["media_id"], "event_type": "x"}
            ]}, sys.stdout)
        """)
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "media_imported", {"media_id": media_id})
        self.assertEqual(result["executed"], [])
        self.assertEqual(len(result["failed"]), 1)
        self.assertEqual(list_timeline(self.conn, media_id), [])

    def test_a_failed_action_still_counts_toward_plugin_error_disable(self):
        manifest = make_manifest()
        self._write_plugin(manifest, """
            import json, sys
            json.dump({"actions": [{"type": "create_notification", "title": "nope"}]}, sys.stdout)
        """)
        run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        plugin = plugins.get_plugin(self.conn, manifest["id"])
        self.assertEqual(plugin["error_count"], 1)

    def test_unknown_action_type_is_reported_not_silently_dropped(self):
        manifest = make_manifest()
        self._write_plugin(manifest, """
            import json, sys
            json.dump({"actions": [{"type": "delete_the_whole_library"}]}, sys.stdout)
        """)
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        self.assertEqual(result["executed"], [])
        self.assertEqual(len(result["failed"]), 1)
        self.assertIn("Unknown action type", result["failed"][0]["error"])

    def test_set_plugin_data_needs_no_capability_or_permission(self):
        # Self-scoped, always allowed for any enabled plugin.
        manifest = make_manifest(capabilities=[], permissions=[])
        self._write_plugin(manifest, """
            import json, sys
            json.dump({"actions": [{"type": "set_plugin_data", "key": "k", "value": "v"}]}, sys.stdout)
        """)
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        self.assertEqual(len(result["executed"]), 1)
        self.assertEqual(plugins.get_plugin_data(self.conn, manifest["id"], "k"), "v")

    # -- lifecycle / gating -------------------------------------------------

    def test_disabled_plugin_does_not_run(self):
        manifest = make_manifest()
        self._write_plugin(manifest, "import json, sys; json.dump({}, sys.stdout)")
        plugins.disable_plugin(self.conn, manifest["id"])
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        self.assertEqual(result, {"ran": False, "reason": "not_enabled"})

    def test_safe_mode_blocks_every_plugin_run(self):
        manifest = make_manifest()
        self._write_plugin(manifest, "import json, sys; json.dump({}, sys.stdout)")
        set_setting(self.conn, "safe_mode_enabled", "true")
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        self.assertEqual(result, {"ran": False, "reason": "safe_mode_active"})

    def test_plugin_with_no_entry_point_is_not_an_error(self):
        # A purely declarative plugin (a theme, e.g.) is still valid.
        manifest = make_manifest(entry_point=None)
        plugins.install_plugin(self.conn, manifest)
        plugins.enable_plugin(self.conn, manifest["id"])
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        self.assertEqual(result, {"ran": False, "reason": "no_entry_point"})

    def test_missing_entry_point_file_is_a_logged_plugin_error(self):
        manifest = make_manifest()
        plugins.install_plugin(self.conn, manifest)
        plugins.enable_plugin(self.conn, manifest["id"])
        (self.plugins_dir / manifest["id"]).mkdir()  # folder exists, main.py doesn't
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        self.assertEqual(result["reason"], "entry_point_missing")
        self.assertEqual(plugins.get_plugin(self.conn, manifest["id"])["error_count"], 1)

    def test_unknown_plugin_id_raises(self):
        with self.assertRaises(ValueError):
            run_plugin(self.conn, self.plugins_dir, "does.not.exist", "test", {})

    # -- misbehaving plugins --------------------------------------------------

    def test_a_crashing_plugin_is_caught_not_propagated(self):
        manifest = make_manifest()
        self._write_plugin(manifest, "import sys; sys.exit(1)")
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        self.assertEqual(result["reason"], "crashed")
        self.assertEqual(plugins.get_plugin(self.conn, manifest["id"])["error_count"], 1)

    def test_invalid_json_response_is_caught(self):
        manifest = make_manifest()
        self._write_plugin(manifest, "print('not json at all')")
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        self.assertEqual(result["reason"], "invalid_response")

    def test_a_response_that_is_valid_json_but_not_an_object_is_caught(self):
        manifest = make_manifest()
        self._write_plugin(manifest, "import json, sys; json.dump([1, 2, 3], sys.stdout)")
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        self.assertEqual(result["reason"], "invalid_response")

    def test_a_hanging_plugin_is_killed_at_the_timeout(self):
        manifest = make_manifest()
        self._write_plugin(manifest, "import time; time.sleep(30)")
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {}, timeout_seconds=0.5)
        self.assertEqual(result, {"ran": False, "reason": "timeout"})

    def test_no_actions_at_all_is_a_perfectly_valid_response(self):
        manifest = make_manifest()
        self._write_plugin(manifest, 'import json, sys; json.dump({"log": "just observed, did nothing"}, sys.stdout)')
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        self.assertTrue(result["ran"])
        self.assertEqual(result["executed"], [])
        self.assertEqual(result["log"], "just observed, did nothing")

    def test_empty_stdout_is_treated_as_no_actions_not_an_error(self):
        manifest = make_manifest()
        self._write_plugin(manifest, "pass")  # writes nothing at all
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "test", {})
        self.assertTrue(result["ran"])
        self.assertEqual(result["executed"], [])

    # -- commands share the same path as events ------------------------------

    def test_a_command_invocation_uses_the_same_contract_as_an_event(self):
        manifest = make_manifest(capabilities=["command_palette_command"], permissions=["register_commands"])
        self._write_plugin(manifest, """
            import json, sys
            request = json.loads(sys.stdin.read())
            json.dump({"log": f"got event={request['event']!r}"}, sys.stdout)
        """)
        result = run_plugin(self.conn, self.plugins_dir, manifest["id"], "command:say_hello", {"who": "world"})
        self.assertEqual(result["log"], "got event='command:say_hello'")


if __name__ == "__main__":
    unittest.main()
