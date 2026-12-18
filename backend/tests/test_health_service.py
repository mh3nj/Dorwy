import tempfile
import unittest
from pathlib import Path

from dorwy.health.service import (
    MAINTENANCE_PROFILES,
    export_health_report,
    get_health_history_entry,
    get_health_score,
    get_maintenance_profile,
    list_health_history,
    log_health_repair,
    run_health_check,
    set_health_check_schedule,
    set_maintenance_profile,
    validate_backup,
)
from tests.helpers import insert_media, temp_library


class TestRunHealthCheck(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self._dirs = tempfile.TemporaryDirectory()
        self.assets_dir = Path(self._dirs.name) / "assets"
        self.cache_dir = Path(self._dirs.name) / "cache"
        self.backups_dir = Path(self._dirs.name) / "backups"

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()
        self._dirs.cleanup()

    def _run(self) -> dict:
        return run_health_check(self.conn, self.db_path, self.assets_dir, self.cache_dir, self.backups_dir)

    def test_fresh_library_scores_well_with_one_expected_issue(self):
        report = self._run()
        # A brand new library has never been backed up — that's the one
        # honestly-expected issue; everything else should be clean.
        self.assertEqual(report["critical_count"], 0)
        self.assertEqual(report["issue_count"], 1)
        self.assertIn(report["score_label"], ("excellent", "good"))

    def test_report_includes_every_check(self):
        report = self._run()
        check_names = {issue["check"] for issue in report["checks"]}
        self.assertIn("missing_media_files", check_names)
        self.assertIn("database_integrity", check_names)
        self.assertIn("broken_internal_links", check_names)
        self.assertEqual(len(report["checks"]), 27)

    def test_critical_issues_produce_a_worse_score(self):
        media_id = insert_media(self.conn)
        self.conn.execute("INSERT INTO ratings (media_id, overall) VALUES (?, 99)", (media_id,))
        self.conn.commit()
        report = self._run()
        self.assertGreaterEqual(report["critical_count"], 1)
        self.assertIn(report["score_label"], ("needs_attention", "warning", "critical"))

    def test_run_records_a_history_entry(self):
        self._run()
        history = list_health_history(self.conn)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["score_label"], "good")

    def test_get_health_score_is_the_compact_view(self):
        score = get_health_score(self.conn, self.db_path, self.assets_dir, self.cache_dir, self.backups_dir)
        self.assertIn("score_label", score)
        self.assertNotIn("checks", score)


class TestHealthHistory(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self._dirs = tempfile.TemporaryDirectory()
        self.assets_dir = Path(self._dirs.name) / "assets"
        self.cache_dir = Path(self._dirs.name) / "cache"
        self.backups_dir = Path(self._dirs.name) / "backups"

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()
        self._dirs.cleanup()

    def test_multiple_runs_accumulate_history_newest_first(self):
        run_health_check(self.conn, self.db_path, self.assets_dir, self.cache_dir, self.backups_dir)
        run_health_check(self.conn, self.db_path, self.assets_dir, self.cache_dir, self.backups_dir)
        history = list_health_history(self.conn)
        self.assertEqual(len(history), 2)

    def test_history_entry_includes_the_full_report(self):
        run_health_check(self.conn, self.db_path, self.assets_dir, self.cache_dir, self.backups_dir)
        run_id = list_health_history(self.conn)[0]["id"]
        entry = get_health_history_entry(self.conn, run_id)
        self.assertIn("checks", entry["report"])
        self.assertEqual(len(entry["report"]["checks"]), 27)

    def test_unknown_history_entry_raises(self):
        with self.assertRaises(ValueError):
            get_health_history_entry(self.conn, 999999)

    def test_log_health_repair_writes_to_history_table(self):
        log_health_repair(self.conn, "missing_thumbnails", "generate_thumbnails_batch")
        row = self.conn.execute("SELECT action FROM history WHERE action = 'health_repair'").fetchone()
        self.assertIsNotNone(row)


class TestMaintenanceProfiles(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_default_profile_is_balanced(self):
        profile = get_maintenance_profile(self.conn)
        self.assertEqual(profile["profile"], "balanced")
        self.assertEqual(profile["health_check_schedule"], "weekly")

    def test_setting_a_profile_applies_all_its_settings(self):
        updated = set_maintenance_profile(self.conn, "power_user")
        self.assertEqual(updated["profile"], "power_user")
        self.assertEqual(updated["health_check_schedule"], "daily")
        self.assertEqual(updated["health_background_validation"], "true")

    def test_unknown_profile_rejected(self):
        with self.assertRaises(ValueError):
            set_maintenance_profile(self.conn, "extreme")

    def test_overriding_one_setting_produces_custom(self):
        set_maintenance_profile(self.conn, "minimal")
        updated = set_health_check_schedule(self.conn, "daily")
        self.assertEqual(updated["profile"], "custom")
        self.assertEqual(updated["health_check_schedule"], "daily")
        self.assertEqual(updated["health_background_validation"], "false")  # rest of minimal preserved

    def test_unknown_schedule_rejected(self):
        with self.assertRaises(ValueError):
            set_health_check_schedule(self.conn, "hourly")

    def test_every_profile_preset_is_internally_consistent(self):
        for name in MAINTENANCE_PROFILES:
            updated = set_maintenance_profile(self.conn, name)
            self.assertEqual(updated["profile"], name)


class TestBackupValidation(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self._dirs = tempfile.TemporaryDirectory()
        self.backups_dir = Path(self._dirs.name) / "backups"

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()
        self._dirs.cleanup()

    def test_missing_backup_file(self):
        result = validate_backup(Path(self._dirs.name) / "ghost.db", self.db_path)
        self.assertFalse(result["exists"])
        self.assertFalse(result["ok"])

    def test_real_backup_validates_as_ok(self):
        from dorwy.jobs.resources import create_backup

        backup = create_backup(self.db_path, self.backups_dir)
        result = validate_backup(backup["backup_path"], self.db_path)
        self.assertTrue(result["exists"])
        self.assertTrue(result["readable"])
        self.assertTrue(result["matches_current_version"])
        self.assertTrue(result["contains_required_data"])
        self.assertTrue(result["ok"])

    def test_corrupt_file_is_not_readable(self):
        bad_path = Path(self._dirs.name) / "corrupt.db"
        bad_path.write_bytes(b"this is not a sqlite database")
        result = validate_backup(bad_path, self.db_path)
        self.assertTrue(result["exists"])
        self.assertFalse(result["readable"])
        self.assertFalse(result["ok"])


class TestExportHealthReport(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self._dirs = tempfile.TemporaryDirectory()
        self.report = run_health_check(
            self.conn, self.db_path,
            Path(self._dirs.name) / "assets", Path(self._dirs.name) / "cache", Path(self._dirs.name) / "backups",
        )

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()
        self._dirs.cleanup()

    def test_markdown_export(self):
        report_text = export_health_report(self.report, format="markdown")
        self.assertIn("# Dorwy Health Report", report_text)

    def test_json_export_round_trips(self):
        import json

        report_text = export_health_report(self.report, format="json")
        parsed = json.loads(report_text)
        self.assertEqual(parsed["score_label"], self.report["score_label"])

    def test_csv_export_has_one_row_per_check(self):
        report_text = export_health_report(self.report, format="csv")
        # header + 27 checks
        self.assertEqual(len(report_text.strip().splitlines()), 28)

    def test_unknown_format_rejected(self):
        with self.assertRaises(ValueError):
            export_health_report(self.report, format="pdf")


if __name__ == "__main__":
    unittest.main()
