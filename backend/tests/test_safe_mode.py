import unittest

from dorwy.automation import service as automation
from dorwy.jobs import service as jobs
from dorwy.plugins import service as plugins
from dorwy.settings import service as settings
from tests.helpers import insert_media, temp_library


class SafeModeAutomationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Test Movie", media_type="movie")
        automation.create_rule(
            self.conn,
            name="Tag it",
            trigger="rating_changed",
            actions=[{"type": "add_tag", "tag_name": "rated"}],
        )

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_rule_fires_normally_outside_safe_mode(self):
        results = automation.dispatch_event(self.conn, "rating_changed", self.media_id)
        self.assertEqual(len(results), 1)

    def test_rule_does_not_fire_while_safe_mode_active(self):
        settings.enable_safe_mode(self.conn)
        results = automation.dispatch_event(self.conn, "rating_changed", self.media_id)
        self.assertEqual(results, [])

    def test_rule_fires_again_after_safe_mode_disabled(self):
        settings.enable_safe_mode(self.conn)
        automation.dispatch_event(self.conn, "rating_changed", self.media_id)
        settings.disable_safe_mode(self.conn)
        results = automation.dispatch_event(self.conn, "rating_changed", self.media_id)
        self.assertEqual(len(results), 1)


class SafeModePluginTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        plugins.install_plugin(
            self.conn,
            {
                "id": "com.example.test",
                "name": "Test",
                "version": "1.0.0",
                "sdk_version": "1.0",
                "capabilities": [],
                "permissions": [],
                "subscribes_to": ["media_imported"],
            },
        )
        plugins.enable_plugin(self.conn, "com.example.test")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_event_reaches_plugin_normally(self):
        logged = plugins.dispatch_plugin_event(self.conn, "media_imported", {})
        self.assertEqual(len(logged), 1)

    def test_event_does_not_reach_plugin_while_safe_mode_active(self):
        settings.enable_safe_mode(self.conn)
        logged = plugins.dispatch_plugin_event(self.conn, "media_imported", {})
        self.assertEqual(logged, [])
        # The plugin itself is untouched — still installed and enabled,
        # just not receiving events. Safe Mode quiets effects, it
        # doesn't rewrite state.
        plugin = plugins.get_plugin(self.conn, "com.example.test")
        self.assertEqual(plugin["state"], "enabled")


class SafeModeJobTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_job_creation_works_normally(self):
        job = jobs.create_job(self.conn, "rebuild_search_index", "maintenance")
        self.assertEqual(job["status"], "pending")

    def test_job_creation_blocked_while_safe_mode_active(self):
        settings.enable_safe_mode(self.conn)
        with self.assertRaises(ValueError):
            jobs.create_job(self.conn, "rebuild_search_index", "maintenance")

    def test_job_creation_works_again_after_disabling_safe_mode(self):
        settings.enable_safe_mode(self.conn)
        settings.disable_safe_mode(self.conn)
        job = jobs.create_job(self.conn, "rebuild_search_index", "maintenance")
        self.assertEqual(job["status"], "pending")


if __name__ == "__main__":
    unittest.main()
