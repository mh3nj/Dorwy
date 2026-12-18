import unittest

from dorwy.jobs.service import (
    cancel_job,
    clear_finished_jobs,
    complete_job,
    create_job,
    delete_job,
    delete_job_log,
    duplicate_job,
    export_job_log,
    fail_job,
    get_job,
    list_job_logs,
    list_jobs,
    log_job_message,
    pause_job,
    resume_job,
    retry_job,
    set_job_priority,
    start_job,
    update_job_progress,
)
from tests.helpers import temp_library


class TestJobCreation(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_create_job_starts_pending(self):
        job = create_job(self.conn, "library_scan", "import", payload={"root_path": "/tmp/x"})
        self.assertEqual(job["status"], "pending")
        self.assertEqual(job["payload"], {"root_path": "/tmp/x"})

    def test_unknown_priority_rejected(self):
        with self.assertRaises(ValueError):
            create_job(self.conn, "x", "y", priority="urgent")

    def test_job_with_completed_dependency_starts_pending(self):
        dep = create_job(self.conn, "a", "import")
        start_job(self.conn, dep["id"])
        complete_job(self.conn, dep["id"])

        job = create_job(self.conn, "b", "import", depends_on_job_id=dep["id"])
        self.assertEqual(job["status"], "pending")

    def test_job_with_incomplete_dependency_starts_waiting(self):
        dep = create_job(self.conn, "a", "import")
        job = create_job(self.conn, "b", "import", depends_on_job_id=dep["id"])
        self.assertEqual(job["status"], "waiting")

    def test_dependency_completing_releases_waiting_job(self):
        dep = create_job(self.conn, "a", "import")
        job = create_job(self.conn, "b", "import", depends_on_job_id=dep["id"])

        start_job(self.conn, dep["id"])
        complete_job(self.conn, dep["id"])

        self.assertEqual(get_job(self.conn, job["id"])["status"], "pending")

    def test_unknown_dependency_raises(self):
        with self.assertRaises(ValueError):
            create_job(self.conn, "b", "import", depends_on_job_id=999999)

    def test_get_unknown_job_raises(self):
        with self.assertRaises(ValueError):
            get_job(self.conn, 999999)


class TestJobLifecycle(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.job = create_job(self.conn, "verify_media_files", "maintenance")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_start_sets_running_and_started_at(self):
        started = start_job(self.conn, self.job["id"])
        self.assertEqual(started["status"], "running")
        self.assertIsNotNone(started["started_at"])

    def test_cannot_start_a_waiting_job(self):
        dep = create_job(self.conn, "a", "import")
        waiting = create_job(self.conn, "b", "import", depends_on_job_id=dep["id"])
        with self.assertRaises(ValueError):
            start_job(self.conn, waiting["id"])

    def test_progress_updates(self):
        start_job(self.conn, self.job["id"])
        updated = update_job_progress(self.conn, self.job["id"], 5, 10, step="Checking")
        self.assertEqual(updated["progress_current"], 5)
        self.assertEqual(updated["progress_total"], 10)
        self.assertEqual(updated["current_step"], "Checking")

    def test_complete_sets_result_and_full_progress(self):
        start_job(self.conn, self.job["id"])
        update_job_progress(self.conn, self.job["id"], 3, 10)
        done = complete_job(self.conn, self.job["id"], result={"checked": 10})
        self.assertEqual(done["status"], "completed")
        self.assertEqual(done["result"], {"checked": 10})
        self.assertEqual(done["progress_current"], 10)
        self.assertIsNotNone(done["finished_at"])

    def test_fail_records_error_message(self):
        start_job(self.conn, self.job["id"])
        failed = fail_job(self.conn, self.job["id"], "Disk read error")
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["error_message"], "Disk read error")

    def test_pause_and_resume(self):
        start_job(self.conn, self.job["id"])
        paused = pause_job(self.conn, self.job["id"])
        self.assertEqual(paused["status"], "paused")
        resumed = resume_job(self.conn, self.job["id"])
        self.assertEqual(resumed["status"], "pending")

    def test_cannot_resume_a_non_paused_job(self):
        with self.assertRaises(ValueError):
            resume_job(self.conn, self.job["id"])

    def test_cancel_from_pending(self):
        cancelled = cancel_job(self.conn, self.job["id"])
        self.assertEqual(cancelled["status"], "cancelled")

    def test_cannot_cancel_a_completed_job(self):
        start_job(self.conn, self.job["id"])
        complete_job(self.conn, self.job["id"])
        with self.assertRaises(ValueError):
            cancel_job(self.conn, self.job["id"])

    def test_retry_resets_a_failed_job(self):
        start_job(self.conn, self.job["id"])
        update_job_progress(self.conn, self.job["id"], 5, 10)
        fail_job(self.conn, self.job["id"], "boom")

        retried = retry_job(self.conn, self.job["id"])
        self.assertEqual(retried["status"], "retrying")
        self.assertIsNone(retried["error_message"])
        self.assertEqual(retried["progress_current"], 0)

    def test_cannot_retry_a_job_that_never_failed(self):
        with self.assertRaises(ValueError):
            retry_job(self.conn, self.job["id"])

    def test_duplicate_creates_a_fresh_pending_job_with_same_payload(self):
        job = create_job(self.conn, "library_scan", "import", payload={"root_path": "/x"}, priority="high")
        dup = duplicate_job(self.conn, job["id"])
        self.assertNotEqual(dup["id"], job["id"])
        self.assertEqual(dup["status"], "pending")
        self.assertEqual(dup["payload"], {"root_path": "/x"})
        self.assertEqual(dup["priority"], "high")

    def test_set_job_priority(self):
        updated = set_job_priority(self.conn, self.job["id"], "critical")
        self.assertEqual(updated["priority"], "critical")

    def test_set_unknown_priority_rejected(self):
        with self.assertRaises(ValueError):
            set_job_priority(self.conn, self.job["id"], "urgent")

    def test_delete_job(self):
        delete_job(self.conn, self.job["id"])
        with self.assertRaises(ValueError):
            get_job(self.conn, self.job["id"])


class TestJobListing(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_ordered_by_priority_then_recency(self):
        create_job(self.conn, "a", "import", priority="low")
        high = create_job(self.conn, "b", "import", priority="high")
        create_job(self.conn, "c", "import", priority="normal")
        critical = create_job(self.conn, "d", "import", priority="critical")

        jobs = list_jobs(self.conn)
        self.assertEqual(jobs[0]["id"], critical["id"])
        self.assertEqual(jobs[1]["id"], high["id"])

    def test_filter_by_status(self):
        job = create_job(self.conn, "a", "import")
        start_job(self.conn, job["id"])
        create_job(self.conn, "b", "import")

        running = list_jobs(self.conn, status="running")
        self.assertEqual(len(running), 1)
        self.assertEqual(running[0]["id"], job["id"])

    def test_filter_by_category(self):
        create_job(self.conn, "a", "import")
        create_job(self.conn, "b", "maintenance")
        self.assertEqual(len(list_jobs(self.conn, category="maintenance")), 1)

    def test_clear_finished_jobs_leaves_failed_ones(self):
        completed = create_job(self.conn, "a", "import")
        start_job(self.conn, completed["id"])
        complete_job(self.conn, completed["id"])

        cancelled = create_job(self.conn, "b", "import")
        cancel_job(self.conn, cancelled["id"])

        failed = create_job(self.conn, "c", "import")
        start_job(self.conn, failed["id"])
        fail_job(self.conn, failed["id"], "boom")

        cleared = clear_finished_jobs(self.conn)
        self.assertEqual(cleared, 2)
        remaining = list_jobs(self.conn)
        self.assertEqual([job["id"] for job in remaining], [failed["id"]])


class TestJobLogs(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.job = create_job(self.conn, "a", "import")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_lifecycle_events_are_logged_automatically(self):
        start_job(self.conn, self.job["id"])
        complete_job(self.conn, self.job["id"])
        logs = list_job_logs(self.conn, self.job["id"])
        messages = [entry["message"] for entry in logs]
        self.assertIn("Job started", messages)
        self.assertIn("Job completed", messages)

    def test_custom_log_message(self):
        log_job_message(self.conn, self.job["id"], "Halfway there", level="info")
        logs = list_job_logs(self.conn, self.job["id"])
        self.assertEqual(logs[-1]["message"], "Halfway there")

    def test_export_job_log_includes_every_entry(self):
        start_job(self.conn, self.job["id"])
        fail_job(self.conn, self.job["id"], "Disk full")
        exported = export_job_log(self.conn, self.job["id"])
        self.assertIn("Job started", exported)
        self.assertIn("Disk full", exported)

    def test_delete_job_log_clears_entries(self):
        start_job(self.conn, self.job["id"])
        delete_job_log(self.conn, self.job["id"])
        self.assertEqual(list_job_logs(self.conn, self.job["id"]), [])


if __name__ == "__main__":
    unittest.main()
