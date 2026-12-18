import unittest
from datetime import datetime

from dorwy.notifications import service as notifications
from dorwy.notifications.digest import build_digest_content, run_daily_digest
from dorwy.settings.service import get_setting, set_setting
from tests.helpers import insert_media, temp_library


class DailyDigestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def _insert_watched_anniversary(self, title="Old Favorite", years_ago=2):
        media_id = insert_media(self.conn, title=title)
        target = datetime.now()
        past = target.replace(year=target.year - years_ago)
        with self.conn:
            self.conn.execute(
                "INSERT INTO history (media_id, action, created_at) VALUES (?, 'watched', ?)",
                (media_id, past.isoformat(sep=" ")),
            )

    def test_disabled_by_setting_returns_none_and_notifies_nothing(self):
        set_setting(self.conn, "daily_digest_enabled", "false")
        self._insert_watched_anniversary()
        result = run_daily_digest(self.conn)
        self.assertIsNone(result)
        self.assertEqual(notifications.list_notifications(self.conn), [])

    def test_enabled_with_content_notifies(self):
        set_setting(self.conn, "daily_digest_enabled", "true")
        self._insert_watched_anniversary(title="Spirited Away")
        result = run_daily_digest(self.conn)
        self.assertIsNotNone(result)
        self.assertTrue(result["notified"])
        self.assertEqual(len(result["anniversaries"]), 1)
        feed = notifications.list_notifications(self.conn)
        self.assertEqual(len(feed), 1)
        self.assertEqual(feed[0]["category"], "daily_digest")

    def test_enabled_with_nothing_to_report_does_not_notify(self):
        set_setting(self.conn, "daily_digest_enabled", "true")
        result = run_daily_digest(self.conn)
        self.assertIsNotNone(result)
        self.assertFalse(result["notified"])
        self.assertEqual(notifications.list_notifications(self.conn), [])

    def test_runs_at_most_once_per_calendar_day(self):
        set_setting(self.conn, "daily_digest_enabled", "true")
        self._insert_watched_anniversary()
        first = run_daily_digest(self.conn)
        self.assertIsNotNone(first)
        second = run_daily_digest(self.conn)
        self.assertIsNone(second)
        self.assertEqual(len(notifications.list_notifications(self.conn)), 1)

    def test_force_bypasses_the_once_per_day_gate(self):
        set_setting(self.conn, "daily_digest_enabled", "true")
        self._insert_watched_anniversary()
        run_daily_digest(self.conn)
        forced = run_daily_digest(self.conn, force=True)
        self.assertIsNotNone(forced)
        self.assertEqual(len(notifications.list_notifications(self.conn)), 2)

    def test_force_still_respects_the_disabled_setting(self):
        set_setting(self.conn, "daily_digest_enabled", "false")
        self._insert_watched_anniversary()
        result = run_daily_digest(self.conn, force=True)
        self.assertIsNone(result)

    def test_records_last_run_date(self):
        set_setting(self.conn, "daily_digest_enabled", "true")
        self.assertEqual(get_setting(self.conn, "daily_digest_last_run_date"), "")
        run_daily_digest(self.conn)
        self.assertEqual(
            get_setting(self.conn, "daily_digest_last_run_date"),
            datetime.now().date().isoformat(),
        )

    def test_build_digest_content_has_no_side_effects(self):
        set_setting(self.conn, "daily_digest_enabled", "true")
        self._insert_watched_anniversary()
        build_digest_content(self.conn)
        self.assertEqual(notifications.list_notifications(self.conn), [])
        self.assertEqual(get_setting(self.conn, "daily_digest_last_run_date"), "")


if __name__ == "__main__":
    unittest.main()
