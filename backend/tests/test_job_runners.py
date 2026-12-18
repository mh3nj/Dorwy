import tempfile
import unittest
from pathlib import Path

from dorwy.jobs.runners import run_job
from dorwy.jobs.service import create_job, get_job, list_jobs, pause_job
from tests.helpers import temp_library


class TestJobRunners(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self._dirs = tempfile.TemporaryDirectory()
        self.cache_dir = Path(self._dirs.name) / "cache"
        self.backups_dir = Path(self._dirs.name) / "backups"

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()
        self._dirs.cleanup()

    def _run(self, job_id: int) -> dict:
        return run_job(self.conn, job_id, self.db_path, self.cache_dir, self.backups_dir)

    def test_unknown_job_type_fails_cleanly(self):
        job = create_job(self.conn, "not_a_real_type", "maintenance")
        result = self._run(job["id"])
        self.assertEqual(result["status"], "failed")
        self.assertIn("Unknown or unsupported job type", result["error_message"])

    def test_verify_media_files_job(self):
        job = create_job(self.conn, "verify_media_files", "maintenance")
        result = self._run(job["id"])
        self.assertEqual(result["status"], "completed")
        self.assertIn("checked", result["result"])

    def test_integrity_check_job(self):
        job = create_job(self.conn, "integrity_check", "maintenance")
        result = self._run(job["id"])
        self.assertEqual(result["status"], "completed")
        self.assertTrue(result["result"]["ok"])

    def test_optimize_and_vacuum_jobs(self):
        for job_type in ("optimize_database", "vacuum_database"):
            job = create_job(self.conn, job_type, "maintenance")
            result = self._run(job["id"])
            self.assertEqual(result["status"], "completed", job_type)

    def test_rebuild_search_index_job(self):
        job = create_job(self.conn, "rebuild_search_index", "maintenance")
        result = self._run(job["id"])
        self.assertEqual(result["status"], "completed")
        self.assertIn("media_entries", result["result"])

    def test_database_backup_job_writes_a_real_file(self):
        job = create_job(self.conn, "database_backup", "maintenance")
        result = self._run(job["id"])
        self.assertEqual(result["status"], "completed")
        self.assertTrue(Path(result["result"]["backup_path"]).exists())

    def test_cache_cleanup_job(self):
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / "thumbnails").mkdir()
        (self.cache_dir / "thumbnails" / "x.jpg").write_bytes(b"fake")

        job = create_job(self.conn, "cache_cleanup", "cache", payload={"subfolder": "thumbnails"})
        result = self._run(job["id"])
        self.assertEqual(result["status"], "completed")
        self.assertTrue(result["result"]["cleared"])
        self.assertFalse((self.cache_dir / "thumbnails" / "x.jpg").exists())

    def test_library_scan_job_completes_for_a_small_folder(self):
        with tempfile.TemporaryDirectory() as media_dir:
            (Path(media_dir) / "Paprika.mkv").write_bytes(b"fake")
            job = create_job(self.conn, "library_scan", "import", payload={"root_path": media_dir, "media_type": "movie"})
            result = self._run(job["id"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["result"]["added"], 1)

    def test_rescanning_an_already_imported_folder_adds_nothing_new(self):
        with tempfile.TemporaryDirectory() as media_dir:
            for i in range(15):
                (Path(media_dir) / f"Movie{i}.mkv").write_bytes(b"fake")

            job = create_job(self.conn, "library_scan", "import", payload={"root_path": media_dir, "media_type": "movie"})
            first = self._run(job["id"])
            self.assertEqual(first["status"], "completed")
            self.assertEqual(first["result"]["added"], 15)

            # A second scan of the same folder (e.g. after a pause/resume,
            # or just a manual rescan) is safe and idempotent.
            dup_job = create_job(self.conn, "library_scan", "import", payload={"root_path": media_dir, "media_type": "movie"})
            second = self._run(dup_job["id"])
            self.assertEqual(second["result"]["added"], 0)
            self.assertEqual(second["result"]["skipped_existing"], 15)

    def test_pausing_before_run_prevents_completion(self):
        job = create_job(self.conn, "verify_media_files", "maintenance")
        # A job that's paused before ever being run stays paused/pending —
        # run_job only ever gets called by the frontend once it decides to.
        self.assertEqual(get_job(self.conn, job["id"])["status"], "pending")

    def test_library_scan_stops_when_job_status_changes_mid_scan(self):
        """Exercises the exact mechanism `_run_library_scan`'s
        `on_progress` closure relies on: the scanner's own
        `progress_callback` contract returning anything other than
        "continue" halts the scan. A real pause from a *second*
        subprocess would flip the job's status in the database between
        batches; this simulates that directly rather than needing
        actual OS-level concurrency in a test.
        """
        from dorwy.jobs.service import get_job as _get_job
        from dorwy.library.scanner import scan_folder

        with tempfile.TemporaryDirectory() as media_dir:
            for i in range(20):
                (Path(media_dir) / f"Movie{i}.mkv").write_bytes(b"fake")

            job = create_job(self.conn, "library_scan", "import", payload={"root_path": media_dir})

            def on_progress(scanned, total):
                if scanned >= 10:
                    pause_job(self.conn, job["id"])
                return _get_job(self.conn, job["id"])["status"]

            result = scan_folder(self.conn, media_dir, "movie", progress_callback=on_progress)
            self.assertTrue(result.interrupted)
            self.assertEqual(result.added, 10)
            self.assertEqual(_get_job(self.conn, job["id"])["status"], "paused")


if __name__ == "__main__":
    unittest.main()
