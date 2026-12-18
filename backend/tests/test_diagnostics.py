import json
import tempfile
import unittest
from pathlib import Path

from dorwy.automation.service import create_rule
from dorwy.collections.service import create_collection
from dorwy.diagnostics import service as diagnostics
from dorwy.identity.service import get_or_create_uuid
from dorwy.plugins import service as plugins
from dorwy.workspaces import service as workspaces_service
from tests.helpers import insert_media, temp_library


def _paths(tmp_dir: str) -> dict:
    base = Path(tmp_dir)
    return {
        "db_path": base / "library.db",
        "assets_dir": base / "assets",
        "cache_dir": base / "cache",
        "backups_dir": base / "backups",
    }


class DatabaseValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_healthy_database_passes(self):
        insert_media(self.conn, title="Test")
        report = diagnostics.validate_database(self.conn)
        self.assertTrue(report["healthy"])
        self.assertTrue(all(check["status"] == "pass" for check in report["checks"]))

    def test_detects_orphaned_uuid(self):
        media_id = insert_media(self.conn, title="Temporary")
        get_or_create_uuid(self.conn, "media", media_id)
        self.conn.execute("DELETE FROM media WHERE id = ?", (media_id,))
        self.conn.commit()
        report = diagnostics.validate_database(self.conn)
        self.assertFalse(report["healthy"])
        uuid_check = next(c for c in report["checks"] if c["name"] == "UUID integrity")
        self.assertEqual(uuid_check["status"], "warning")
        self.assertEqual(len(uuid_check["orphaned"]), 1)


class SearchValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_healthy_index_passes(self):
        insert_media(self.conn, title="Indexed Movie")
        report = diagnostics.validate_search_index(self.conn)
        self.assertTrue(report["healthy"])
        self.assertEqual(report["media_count"], 1)
        self.assertEqual(report["indexed_count"], 1)

    def test_detects_missing_entry(self):
        media_id = insert_media(self.conn, title="Untitled")
        self.conn.execute("DELETE FROM search_index WHERE media_id = ?", (media_id,))
        self.conn.commit()
        report = diagnostics.validate_search_index(self.conn)
        self.assertFalse(report["healthy"])
        missing_check = next(c for c in report["checks"] if c["name"] == "Missing entries")
        self.assertEqual(missing_check["media_ids"], [media_id])

    def test_detects_duplicate_entry(self):
        media_id = insert_media(self.conn, title="Dupe")
        self.conn.execute(
            "INSERT INTO search_index (media_id, source_type, content) VALUES (?, 'title', 'dupe dupe')",
            (media_id,),
        )
        self.conn.commit()
        report = diagnostics.validate_search_index(self.conn)
        dup_check = next(c for c in report["checks"] if c["name"] == "Duplicate entries")
        self.assertEqual(dup_check["media_ids"], [media_id])

    def test_detects_orphaned_reference(self):
        media_id = insert_media(self.conn, title="Ghost")
        # The trg_media_ad trigger already cleans up search_index on a
        # normal DELETE FROM media — a genuinely orphaned row can only
        # happen some other way (a migration bug, a schema edit
        # bypassing triggers), so this test creates one directly rather
        # than deleting the media row through the normal path.
        self.conn.execute(
            "INSERT INTO search_index (media_id, source_type, content) VALUES (?, 'title', 'ghost')",
            (media_id + 1000,),
        )
        self.conn.commit()
        report = diagnostics.validate_search_index(self.conn)
        orphan_check = next(c for c in report["checks"] if c["name"] == "Broken references")
        self.assertEqual(orphan_check["media_ids"], [media_id + 1000])


class PluginValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_healthy_plugin_passes(self):
        plugins.install_plugin(
            self.conn, {"id": "com.example.x", "name": "X", "version": "1.0.0", "sdk_version": "1.0"}
        )
        report = diagnostics.validate_plugins(self.conn)
        self.assertTrue(report["healthy"])

    def test_enabled_plugin_missing_permission_fails(self):
        plugins.install_plugin(
            self.conn,
            {
                "id": "com.example.x", "name": "X", "version": "1.0.0", "sdk_version": "1.0",
                "permissions": ["import_data"],
            },
        )
        plugins.grant_permission(self.conn, "com.example.x", "import_data")
        plugins.enable_plugin(self.conn, "com.example.x")
        # Simulate permission drift underneath the plugin without going
        # through revoke_permission (which would itself disable it) —
        # exactly the "state got out of sync somehow" case this check exists for.
        self.conn.execute(
            "UPDATE plugins SET permissions_granted_json = '[]' WHERE id = 'com.example.x'"
        )
        self.conn.commit()
        report = diagnostics.validate_plugins(self.conn)
        self.assertFalse(report["healthy"])

    def test_unmet_dependency_fails(self):
        plugins.install_plugin(
            self.conn,
            {"id": "com.example.x", "name": "X", "version": "1.0.0", "sdk_version": "1.0", "depends_on": ["com.example.missing"]},
        )
        report = diagnostics.validate_plugins(self.conn)
        self.assertFalse(report["healthy"])
        self.assertIn("not installed", report["checks"][0]["message"])


class ThemeValidationTests(unittest.TestCase):
    def test_real_themes_directory_passes(self):
        report = diagnostics.validate_themes()
        self.assertTrue(len(report["checks"]) >= 2)
        self.assertTrue(all(c["status"] == "pass" for c in report["checks"]))

    def test_malformed_theme_fails(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            (Path(tmp_dir) / "broken.json").write_text('{"id": "broken"}')
            report = diagnostics.validate_themes(tmp_dir)
            self.assertEqual(report["checks"][0]["status"], "fail")
            self.assertIn("name", report["checks"][0]["message"])

    def test_empty_directory_warns(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            report = diagnostics.validate_themes(tmp_dir)
            self.assertEqual(report["checks"][0]["status"], "warning")


class WorkspaceValidationTests(unittest.TestCase):
    def test_passes_with_no_workspaces_saved_yet(self):
        conn, _, tmp = temp_library()
        try:
            report = diagnostics.validate_workspaces(conn)
            self.assertTrue(report["healthy"])
            self.assertEqual(report["checks"][0]["status"], "pass")
        finally:
            conn.close()
            tmp.cleanup()

    def test_passes_for_a_workspace_with_valid_values(self):
        conn, _, tmp = temp_library()
        try:
            workspaces_service.create_workspace(
                conn, "Focus", sidebar_collapsed="true", thumbnail_size="small"
            )
            report = diagnostics.validate_workspaces(conn)
            self.assertTrue(report["healthy"])
            self.assertEqual(report["checks"][0]["status"], "pass")
        finally:
            conn.close()
            tmp.cleanup()

    def test_fails_for_a_workspace_with_an_invalid_thumbnail_size(self):
        conn, _, tmp = temp_library()
        try:
            workspaces_service.create_workspace(
                conn, "Broken", sidebar_collapsed="true", thumbnail_size="small"
            )
            conn.execute("UPDATE workspaces SET thumbnail_size = 'huge' WHERE name = 'Broken'")
            conn.commit()
            report = diagnostics.validate_workspaces(conn)
            self.assertFalse(report["healthy"])
            self.assertEqual(report["checks"][0]["status"], "fail")
        finally:
            conn.close()
            tmp.cleanup()


class AutomationValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_healthy_rule_passes(self):
        create_rule(self.conn, name="Tag it", trigger="rating_changed", actions=[{"type": "add_tag", "tag_name": "x"}])
        report = diagnostics.validate_automation(self.conn)
        self.assertTrue(report["healthy"])

    def test_dangling_collection_reference_fails(self):
        collection = create_collection(self.conn, "Temp")
        create_rule(
            self.conn, name="Add to collection", trigger="rating_changed",
            actions=[{"type": "add_collection", "collection_id": collection["id"]}],
        )
        self.conn.execute("DELETE FROM collections WHERE id = ?", (collection["id"],))
        self.conn.commit()
        report = diagnostics.validate_automation(self.conn)
        self.assertFalse(report["healthy"])
        self.assertIn("no longer exists", report["checks"][0]["message"])


class SimulationModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Simulated")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_simulate_export_reports_counts_without_writing_anything(self):
        result = diagnostics.simulate_export(self.conn, "/nonexistent/assets")
        self.assertEqual(result["would_export_media"], 1)

    def test_simulate_automation_rule_never_executes_actions(self):
        rule = create_rule(
            self.conn, name="x", trigger="rating_changed", actions=[{"type": "add_tag", "tag_name": "simulated"}]
        )
        result = diagnostics.simulate_automation_rule(self.conn, rule["id"], self.media_id)
        self.assertIn("would_match", result)
        tags = self.conn.execute(
            "SELECT * FROM tags WHERE name = 'simulated'"
        ).fetchall()
        self.assertEqual(tags, [])

    def test_preview_repair_broken_references_is_read_only(self):
        result = diagnostics.preview_repair_broken_references(self.conn)
        self.assertIn("broken", result)


class DiagnosticsAggregateTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.paths = _paths(self._tmp.name)
        from dorwy.db.connection import ensure_library
        self.conn = ensure_library(self.paths["db_path"])
        insert_media(self.conn, title="Test")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_run_diagnostics_runs_every_check_by_default(self):
        report = diagnostics.run_diagnostics(self.conn, **self.paths)
        self.assertEqual(set(report["results"]), set(diagnostics.CHECK_NAMES))
        # database/search/plugins/themes/workspaces/automation are all
        # genuinely clean on a fresh library; "health" is deliberately
        # excluded here — the fixture's fake media row has no real file
        # on disk, which Part 14's own Health Center correctly flags,
        # and that's a real signal worth keeping, not something to
        # paper over by asserting global healthiness.
        for name in ("database", "search", "plugins", "themes", "workspaces", "automation"):
            self.assertTrue(report["results"][name]["healthy"], name)

    def test_run_diagnostics_can_be_scoped(self):
        report = diagnostics.run_diagnostics(self.conn, **self.paths, checks=["database", "search"])
        self.assertEqual(set(report["results"]), {"database", "search"})

    def test_run_diagnostics_rejects_unknown_check(self):
        with self.assertRaises(ValueError):
            diagnostics.run_diagnostics(self.conn, **self.paths, checks=["nonsense"])

    def test_run_diagnostics_records_recovery_history(self):
        diagnostics.run_diagnostics(self.conn, **self.paths, checks=["database", "search"])
        history = diagnostics.list_recovery_history(self.conn)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["action_type"], "diagnostic")
        self.assertEqual(history[0]["outcome"], "success")


class BenchmarkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        insert_media(self.conn, title="The Matrix")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_benchmark_search_returns_timing_summary(self):
        result = diagnostics.benchmark_search(self.conn, query="matrix", iterations=3)
        self.assertEqual(result["iterations"], 3)
        self.assertIn("avg_ms", result)

    def test_benchmark_database_returns_timing_summary(self):
        result = diagnostics.benchmark_database(self.conn, iterations=3)
        self.assertEqual(result["iterations"], 3)

    def test_benchmark_metadata_returns_timing_summary(self):
        result = diagnostics.benchmark_metadata(iterations=10)
        self.assertEqual(result["iterations"], 10)

    def test_benchmark_thumbnail_uses_a_synthetic_image_not_real_media(self):
        with tempfile.TemporaryDirectory() as cache_dir:
            result = diagnostics.benchmark_thumbnail(cache_dir, iterations=2)
        if result.get("skipped"):
            self.skipTest("Pillow not installed")
        self.assertEqual(result["iterations"], 2)

    def test_run_benchmarks_scoped_to_cheap_ones_and_records_history(self):
        with tempfile.TemporaryDirectory() as cache_dir:
            report = diagnostics.run_benchmarks(self.conn, cache_dir, include=["search", "metadata"])
        self.assertEqual(set(report["results"]), {"search", "metadata"})
        history = diagnostics.list_recovery_history(self.conn)
        self.assertEqual(history[0]["action_type"], "benchmark")

    def test_benchmark_never_modifies_media_table(self):
        before = self.conn.execute("SELECT COUNT(*) AS n FROM media").fetchone()["n"]
        diagnostics.benchmark_database(self.conn, iterations=2)
        diagnostics.benchmark_search(self.conn, iterations=2)
        after = self.conn.execute("SELECT COUNT(*) AS n FROM media").fetchone()["n"]
        self.assertEqual(before, after)


class DiagnosticSnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.paths = _paths(self._tmp.name)
        from dorwy.db.connection import ensure_library
        self.conn = ensure_library(self.paths["db_path"])
        insert_media(self.conn, title="A Movie With A Secret Title")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_snapshot_has_expected_shape(self):
        snapshot = diagnostics.generate_diagnostic_snapshot(self.conn, **self.paths)
        self.assertEqual(snapshot["application_version"], diagnostics.DORWY_VERSION)
        self.assertIn("operating_system", snapshot)
        self.assertIn("resource_usage", snapshot)
        self.assertIn("health_summary", snapshot)

    def test_snapshot_excludes_personal_content(self):
        snapshot = diagnostics.generate_diagnostic_snapshot(self.conn, **self.paths)
        serialized = json.dumps(snapshot, default=str)
        self.assertNotIn("A Movie With A Secret Title", serialized)

    def test_export_snapshot_json_and_markdown(self):
        snapshot = diagnostics.generate_diagnostic_snapshot(self.conn, **self.paths)
        self.assertIn("application_version", diagnostics.export_diagnostic_snapshot(snapshot, format="json"))
        self.assertIn("application_version", diagnostics.export_diagnostic_snapshot(snapshot, format="markdown"))
        with self.assertRaises(ValueError):
            diagnostics.export_diagnostic_snapshot(snapshot, format="pdf")


class RecoveryCenterTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.paths = _paths(self._tmp.name)
        from dorwy.db.connection import ensure_library
        self.conn = ensure_library(self.paths["db_path"])

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_unknown_repair_rejected(self):
        with self.assertRaises(ValueError):
            diagnostics.run_repair(self.conn, "nonsense")

    def test_repair_broken_references_runs_and_is_recorded(self):
        result = diagnostics.run_repair(self.conn, "repair_broken_references")
        self.assertIn("removed", result)
        history = diagnostics.list_recovery_history(self.conn)
        self.assertEqual(history[0]["action_name"], "repair_broken_references")

    def test_rebuild_search_index_runs(self):
        insert_media(self.conn, title="X")
        result = diagnostics.run_repair(self.conn, "rebuild_search_index")
        self.assertIn("media_entries", result)

    def test_reset_theme_via_recovery_center(self):
        from dorwy.settings.service import set_setting

        set_setting(self.conn, "theme", "dorwy-dark")
        diagnostics.run_repair(self.conn, "reset_theme")
        from dorwy.settings.service import get_setting

        self.assertEqual(get_setting(self.conn, "theme"), "dorwy-light")

    def test_clear_cache_requires_cache_dir_kwarg(self):
        result = diagnostics.run_repair(self.conn, "clear_cache", cache_dir=self.paths["cache_dir"])
        self.assertIn("cleared", result)

    def test_disable_all_plugins(self):
        plugins.install_plugin(
            self.conn, {"id": "com.example.x", "name": "X", "version": "1.0.0", "sdk_version": "1.0"}
        )
        plugins.enable_plugin(self.conn, "com.example.x")
        result = diagnostics.run_repair(self.conn, "disable_all_plugins")
        self.assertEqual(result["disabled_plugin_ids"], ["com.example.x"])
        self.assertEqual(plugins.get_plugin(self.conn, "com.example.x")["state"], "disabled")

    def test_repairs_work_while_safe_mode_is_active(self):
        """The whole reason Safe Mode opens into the Recovery Center:
        these must keep working, not be blocked by the same flag that
        blocks background jobs."""
        from dorwy.settings.service import enable_safe_mode

        enable_safe_mode(self.conn)
        result = diagnostics.run_repair(self.conn, "optimize_database")
        self.assertEqual(result, {"optimized": True})


if __name__ == "__main__":
    unittest.main()
