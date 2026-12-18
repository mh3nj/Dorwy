import tempfile
import unittest
from pathlib import Path

from dorwy.jobs.resources import (
    RESOURCE_LIMIT_DEFAULTS,
    clear_cache,
    create_backup,
    get_cache_breakdown,
    get_resource_limits,
    get_resource_usage,
    list_backups,
    restore_backup,
    run_integrity_check,
    set_resource_limit,
)
from tests.helpers import temp_library


class TestResourceUsage(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self._dirs = tempfile.TemporaryDirectory()
        self.cache_dir = Path(self._dirs.name) / "cache"
        self.assets_dir = Path(self._dirs.name) / "assets"

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()
        self._dirs.cleanup()

    def test_usage_reports_real_database_size(self):
        usage = get_resource_usage(self.conn, self.db_path, self.cache_dir, self.assets_dir)
        self.assertGreater(usage["database_size_bytes"], 0)

    def test_empty_cache_and_assets_report_zero(self):
        usage = get_resource_usage(self.conn, self.db_path, self.cache_dir, self.assets_dir)
        self.assertEqual(usage["cache_size_bytes"], 0)
        self.assertEqual(usage["artwork_size_bytes"], 0)

    def test_cpu_and_memory_are_honestly_unavailable(self):
        usage = get_resource_usage(self.conn, self.db_path, self.cache_dir, self.assets_dir)
        self.assertIsNone(usage["cpu_percent"])
        self.assertIsNone(usage["memory_bytes"])

    def test_open_libraries_is_always_one_from_this_processs_view(self):
        usage = get_resource_usage(self.conn, self.db_path, self.cache_dir, self.assets_dir)
        self.assertEqual(usage["open_libraries"], 1)

    def test_active_jobs_reflects_running_jobs(self):
        from dorwy.jobs.service import create_job, start_job

        job = create_job(self.conn, "a", "import")
        start_job(self.conn, job["id"])
        usage = get_resource_usage(self.conn, self.db_path, self.cache_dir, self.assets_dir)
        self.assertEqual(usage["active_jobs"], 1)


class TestResourceLimits(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_defaults_apply_with_no_overrides(self):
        limits = get_resource_limits(self.conn)
        self.assertEqual(limits, RESOURCE_LIMIT_DEFAULTS)

    def test_setting_a_limit_overrides_the_default(self):
        set_resource_limit(self.conn, "max_concurrent_jobs", "5")
        self.assertEqual(get_resource_limits(self.conn)["max_concurrent_jobs"], "5")

    def test_unknown_limit_key_rejected(self):
        with self.assertRaises(ValueError):
            set_resource_limit(self.conn, "max_flying_pigs", "5")


class TestCacheManagement(unittest.TestCase):
    def setUp(self):
        self._dirs = tempfile.TemporaryDirectory()
        self.cache_dir = Path(self._dirs.name) / "cache"
        self.cache_dir.mkdir()
        (self.cache_dir / "thumbnails").mkdir()
        (self.cache_dir / "thumbnails" / "a.jpg").write_bytes(b"1234")
        (self.cache_dir / "previews").mkdir()
        (self.cache_dir / "previews" / "b.jpg").write_bytes(b"12345678")

    def tearDown(self):
        self._dirs.cleanup()

    def test_breakdown_by_subfolder(self):
        breakdown = get_cache_breakdown(self.cache_dir)
        self.assertEqual(breakdown["by_subfolder"]["thumbnails"], 4)
        self.assertEqual(breakdown["by_subfolder"]["previews"], 8)
        self.assertEqual(breakdown["total_bytes"], 12)

    def test_empty_cache_dir(self):
        with tempfile.TemporaryDirectory() as empty_dir:
            breakdown = get_cache_breakdown(Path(empty_dir) / "nonexistent")
            self.assertEqual(breakdown["total_bytes"], 0)

    def test_clear_one_subfolder_leaves_others_intact(self):
        result = clear_cache(self.cache_dir, subfolder="thumbnails")
        self.assertTrue(result["cleared"])
        self.assertEqual(result["bytes_freed"], 4)
        self.assertFalse((self.cache_dir / "thumbnails" / "a.jpg").exists())
        self.assertTrue((self.cache_dir / "previews" / "b.jpg").exists())
        # The subfolder itself is recreated empty, not left missing.
        self.assertTrue((self.cache_dir / "thumbnails").exists())

    def test_clear_everything(self):
        result = clear_cache(self.cache_dir)
        self.assertEqual(result["bytes_freed"], 12)
        self.assertFalse((self.cache_dir / "thumbnails" / "a.jpg").exists())
        self.assertFalse((self.cache_dir / "previews" / "b.jpg").exists())


class TestDatabaseMaintenance(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_integrity_check_on_a_healthy_database(self):
        result = run_integrity_check(self.conn)
        self.assertTrue(result["ok"])
        self.assertEqual(result["messages"], ["ok"])


class TestBackupAndRestore(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self._dirs = tempfile.TemporaryDirectory()
        self.backups_dir = Path(self._dirs.name) / "backups"

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()
        self._dirs.cleanup()

    def test_backup_creates_a_real_readable_database_file(self):
        import sqlite3

        result = create_backup(self.db_path, self.backups_dir)
        backup_path = Path(result["backup_path"])
        self.assertTrue(backup_path.exists())
        self.assertGreater(result["size_bytes"], 0)

        check_conn = sqlite3.connect(str(backup_path))
        tables = {row[0] for row in check_conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        check_conn.close()
        self.assertIn("media", tables)

    def test_backup_captures_uncommitted_wal_writes(self):
        """The whole reason this uses sqlite3's backup API instead of a
        plain file copy: WAL-mode writes can live in a `-wal` sidecar
        file that a naive `shutil.copy2` of just the `.db` file would
        miss entirely."""
        from tests.helpers import insert_media

        insert_media(self.conn, title="Just Committed")
        result = create_backup(self.db_path, self.backups_dir)

        import sqlite3

        check_conn = sqlite3.connect(result["backup_path"])
        titles = [row[0] for row in check_conn.execute("SELECT title FROM media")]
        check_conn.close()
        self.assertIn("Just Committed", titles)

    def test_list_backups_sorted_newest_first(self):
        first = create_backup(self.db_path, self.backups_dir)
        second = create_backup(self.db_path, self.backups_dir)
        backups = list_backups(self.backups_dir)
        self.assertEqual(len(backups), 2)
        self.assertEqual(backups[0]["path"], second["backup_path"])

    def test_list_backups_on_missing_directory(self):
        self.assertEqual(list_backups(Path(self._dirs.name) / "nope"), [])

    def test_restore_brings_back_backed_up_data(self):
        from tests.helpers import insert_media

        insert_media(self.conn, title="Before Backup")
        backup = create_backup(self.db_path, self.backups_dir)

        # Simulate data loss/corruption after the backup.
        insert_media(self.conn, title="After Backup")
        self.conn.close()

        restore_backup(backup["backup_path"], self.db_path)

        import sqlite3

        check_conn = sqlite3.connect(str(self.db_path))
        titles = {row[0] for row in check_conn.execute("SELECT title FROM media")}
        check_conn.close()
        self.assertIn("Before Backup", titles)
        self.assertNotIn("After Backup", titles)

    def test_restore_removes_stale_wal_sidecar(self):
        backup = create_backup(self.db_path, self.backups_dir)
        self.conn.close()

        stale_wal = Path(str(self.db_path) + "-wal")
        stale_wal.write_bytes(b"stale leftover data")

        restore_backup(backup["backup_path"], self.db_path)
        self.assertFalse(stale_wal.exists())

    def test_restore_from_missing_backup_raises(self):
        with self.assertRaises(FileNotFoundError):
            restore_backup(Path(self._dirs.name) / "ghost.db", self.db_path)


if __name__ == "__main__":
    unittest.main()
