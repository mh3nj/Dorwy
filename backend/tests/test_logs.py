import unittest

from dorwy.automation import service as automation
from dorwy.jobs import service as jobs
from dorwy.logs import service as logs
from dorwy.plugins import service as plugins
from tests.helpers import insert_media, temp_library


class LogsServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_log_rejects_unknown_level(self):
        with self.assertRaises(ValueError):
            logs.log(self.conn, "critical", "test", "boom")

    def test_log_then_list(self):
        logs.log(self.conn, "error", "cli:enable_plugin", "Something broke", context={"plugin_id": "x"})
        entries = logs.list_logs(self.conn)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["level"], "error")
        self.assertEqual(entries[0]["context"], {"plugin_id": "x"})

    def test_filter_by_level_and_component(self):
        logs.log(self.conn, "info", "job:library_scan", "started")
        logs.log(self.conn, "error", "job:library_scan", "failed")
        logs.log(self.conn, "error", "cli:x", "other failure")

        self.assertEqual(len(logs.list_logs(self.conn, level="error")), 2)
        self.assertEqual(len(logs.list_logs(self.conn, component="job:library_scan")), 2)
        self.assertEqual(len(logs.list_logs(self.conn, level="error", component="job:library_scan")), 1)

    def test_filter_by_multiple_levels_at_once(self):
        logs.log(self.conn, "info", "cli:a", "started")
        logs.log(self.conn, "warning", "cli:a", "slow")
        logs.log(self.conn, "error", "cli:a", "failed")

        entries = logs.list_logs(self.conn, level=["warning", "error"])
        self.assertEqual({e["level"] for e in entries}, {"warning", "error"})
        self.assertEqual(len(entries), 2)

    def test_multi_level_filter_rejects_unknown_level(self):
        with self.assertRaises(ValueError):
            logs.list_logs(self.conn, level=["warning", "critical"])

    def test_search_matches_message_text(self):
        logs.log(self.conn, "warning", "plugin:x", "disk quota exceeded")
        logs.log(self.conn, "warning", "plugin:x", "permission denied")
        self.assertEqual(len(logs.list_logs(self.conn, search="quota")), 1)
        self.assertEqual(len(logs.list_logs(self.conn, search="nonexistent")), 0)

    def test_list_components(self):
        logs.log(self.conn, "info", "cli:a", "x")
        logs.log(self.conn, "info", "cli:b", "y")
        self.assertEqual(logs.list_components(self.conn), ["cli:a", "cli:b"])

    def test_clear_logs(self):
        logs.log(self.conn, "info", "cli:a", "x")
        logs.log(self.conn, "info", "cli:b", "y")
        cleared = logs.clear_logs(self.conn)
        self.assertEqual(cleared, 2)
        self.assertEqual(logs.list_logs(self.conn), [])

    def test_trims_beyond_max_rows(self):
        original_max = logs.MAX_LOG_ROWS
        logs.MAX_LOG_ROWS = 5
        try:
            for i in range(10):
                logs.log(self.conn, "info", "cli:a", f"message {i}")
            entries = logs.list_logs(self.conn, limit=100)
            self.assertEqual(len(entries), 5)
            # The oldest entries were the ones trimmed — newest survive.
            self.assertEqual(entries[0]["message"], "message 9")
        finally:
            logs.MAX_LOG_ROWS = original_max

    def test_export_json(self):
        logs.log(self.conn, "error", "cli:x", "boom")
        exported = logs.export_logs(self.conn, format="json")
        self.assertIn("boom", exported)

    def test_export_csv(self):
        logs.log(self.conn, "error", "cli:x", "boom")
        exported = logs.export_logs(self.conn, format="csv")
        self.assertIn("id,level,component,message,created_at", exported)
        self.assertIn("boom", exported)

    def test_export_markdown(self):
        logs.log(self.conn, "error", "cli:x", "boom")
        exported = logs.export_logs(self.conn, format="markdown")
        self.assertIn("[ERROR]", exported)
        self.assertIn("boom", exported)

    def test_export_unknown_format_rejected(self):
        with self.assertRaises(ValueError):
            logs.export_logs(self.conn, format="pdf")


class CrossModuleLoggingTests(unittest.TestCase):
    """Real failures in other subsystems should actually reach the
    general log — not just the module-under-test's own record of it."""

    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_failed_job_reaches_the_general_log(self):
        job = jobs.create_job(self.conn, "rebuild_search_index", "maintenance")
        jobs.fail_job(self.conn, job["id"], "disk full")
        entries = logs.list_logs(self.conn, level="error")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["component"], "job:rebuild_search_index")
        self.assertEqual(entries[0]["message"], "disk full")

    def test_plugin_error_reaches_the_general_log(self):
        plugins.install_plugin(
            self.conn,
            {"id": "com.example.x", "name": "X", "version": "1.0.0", "sdk_version": "1.0"},
        )
        plugins.log_plugin_error(self.conn, "com.example.x", "connection refused")
        entries = logs.list_logs(self.conn)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["level"], "warning")
        self.assertEqual(entries[0]["component"], "plugin:com.example.x")

    def test_plugin_auto_disable_logs_as_error_not_warning(self):
        plugins.install_plugin(
            self.conn,
            {"id": "com.example.x", "name": "X", "version": "1.0.0", "sdk_version": "1.0"},
        )
        plugins.enable_plugin(self.conn, "com.example.x")
        for i in range(plugins.PLUGIN_ERROR_DISABLE_THRESHOLD):
            plugins.log_plugin_error(self.conn, "com.example.x", f"failure {i}")
        entries = logs.list_logs(self.conn)
        self.assertEqual(entries[0]["level"], "error")

    def test_automation_rule_failure_reaches_the_general_log(self):
        media_id = insert_media(self.conn, title="Test", media_type="movie")
        # add_collection referencing a nonexistent collection id fails inside _execute_action.
        automation.create_rule(
            self.conn,
            name="Broken rule",
            trigger="rating_changed",
            actions=[{"type": "add_collection", "collection_id": 999999}],
        )
        automation.dispatch_event(self.conn, "rating_changed", media_id)
        entries = logs.list_logs(self.conn, level="error")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["component"], "automation:Broken rule")


if __name__ == "__main__":
    unittest.main()
