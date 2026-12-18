import unittest
from datetime import datetime, timedelta

from dorwy.notifications import service as notifications
from tests.helpers import insert_media, temp_library


class NotificationFeedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_notify_creates_a_row(self):
        media_id = insert_media(self.conn, title="Arrival")
        result = notifications.notify(self.conn, "bookmarks", "Bookmark added", media_id=media_id)
        self.assertIsNotNone(result)
        self.assertEqual(result["category"], "bookmarks")
        self.assertEqual(result["priority"], "normal")
        self.assertIsNone(result["read_at"])

    def test_disabled_category_is_silently_skipped(self):
        notifications.set_preference(self.conn, "bookmarks", False)
        result = notifications.notify(self.conn, "bookmarks", "Bookmark added")
        self.assertIsNone(result)
        self.assertEqual(notifications.list_notifications(self.conn), [])

    def test_unknown_priority_is_rejected(self):
        with self.assertRaises(ValueError):
            notifications.notify(self.conn, "bookmarks", "x", priority="urgent")

    def test_mark_read_and_count_unread(self):
        notifications.notify(self.conn, "bookmarks", "One")
        second = notifications.notify(self.conn, "bookmarks", "Two")
        self.assertEqual(notifications.count_unread(self.conn), 2)

        notifications.mark_read(self.conn, second["id"])
        self.assertEqual(notifications.count_unread(self.conn), 1)

    def test_mark_all_read(self):
        for i in range(3):
            notifications.notify(self.conn, "bookmarks", f"Bookmark {i}")
        marked = notifications.mark_all_read(self.conn)
        self.assertEqual(marked, 3)
        self.assertEqual(notifications.count_unread(self.conn), 0)

    def test_unread_only_filter(self):
        notifications.notify(self.conn, "bookmarks", "One")
        two = notifications.notify(self.conn, "bookmarks", "Two")
        notifications.mark_read(self.conn, two["id"])
        unread = notifications.list_notifications(self.conn, unread_only=True)
        self.assertEqual(len(unread), 1)
        self.assertEqual(unread[0]["title"], "One")

    def test_preferences_default_to_enabled(self):
        prefs = notifications.get_preferences(self.conn)
        self.assertTrue(prefs["bookmarks"])
        self.assertTrue(prefs["journal_entries"])

    def test_preferences_persist_overrides(self):
        notifications.set_preference(self.conn, "favorite_scenes", False)
        prefs = notifications.get_preferences(self.conn)
        self.assertFalse(prefs["favorite_scenes"])
        self.assertTrue(prefs["bookmarks"])  # untouched categories stay enabled


class QuietModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_defaults_to_off(self):
        config = notifications.get_quiet_mode(self.conn)
        self.assertFalse(config["enabled"])
        self.assertFalse(notifications.is_quiet_mode_active(self.conn))

    def test_manual_enable_is_always_active(self):
        notifications.set_quiet_mode(self.conn, enabled=True)
        self.assertTrue(notifications.is_quiet_mode_active(self.conn))

    def test_schedule_window_same_day(self):
        notifications.set_quiet_mode(self.conn, schedule=[{"start": "09:00", "end": "17:00"}])
        noon = datetime(2026, 1, 1, 12, 0)
        midnight = datetime(2026, 1, 1, 23, 0)
        self.assertTrue(notifications.is_quiet_mode_active(self.conn, now=noon))
        self.assertFalse(notifications.is_quiet_mode_active(self.conn, now=midnight))

    def test_schedule_window_wraps_past_midnight(self):
        notifications.set_quiet_mode(self.conn, schedule=[{"start": "21:00", "end": "08:00"}])
        late_night = datetime(2026, 1, 1, 23, 30)
        early_morning = datetime(2026, 1, 2, 6, 0)
        midday = datetime(2026, 1, 2, 13, 0)
        self.assertTrue(notifications.is_quiet_mode_active(self.conn, now=late_night))
        self.assertTrue(notifications.is_quiet_mode_active(self.conn, now=early_morning))
        self.assertFalse(notifications.is_quiet_mode_active(self.conn, now=midday))

    def test_quiet_mode_does_not_suppress_the_notification_row(self):
        notifications.set_quiet_mode(self.conn, enabled=True)
        result = notifications.notify(self.conn, "bookmarks", "Still logged")
        self.assertIsNotNone(result)
        self.assertEqual(len(notifications.list_notifications(self.conn)), 1)


class AnniversaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_finds_action_from_previous_year_near_the_same_date(self):
        media_id = insert_media(self.conn, title="Spirited Away")
        target = datetime(2026, 3, 10)
        past = target.replace(year=2024)
        with self.conn:
            self.conn.execute(
                "INSERT INTO history (media_id, action, created_at) VALUES (?, 'watched', ?)",
                (media_id, past.isoformat(sep=" ")),
            )
        hits = notifications.list_anniversaries(self.conn, on_date=target.date().isoformat())
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["years_ago"], 2)
        self.assertEqual(hits[0]["title"], "Spirited Away")

    def test_ignores_events_outside_the_window(self):
        media_id = insert_media(self.conn, title="Far Off")
        target = datetime(2026, 3, 10)
        far = target.replace(year=2024) - timedelta(days=30)
        with self.conn:
            self.conn.execute(
                "INSERT INTO history (media_id, action, created_at) VALUES (?, 'watched', ?)",
                (media_id, far.isoformat(sep=" ")),
            )
        hits = notifications.list_anniversaries(self.conn, on_date=target.date().isoformat(), window_days=3)
        self.assertEqual(hits, [])

    def test_ignores_this_years_own_events(self):
        insert_media(self.conn, title="Same Year")
        hits = notifications.list_anniversaries(self.conn)
        self.assertEqual(hits, [])

    def test_rated_action_counts_as_an_anniversary(self):
        media_id = insert_media(self.conn, title="Paprika")
        target = datetime(2026, 3, 10)
        past = target.replace(year=2023)
        with self.conn:
            self.conn.execute(
                "INSERT INTO history (media_id, action, created_at) VALUES (?, 'rated', ?)",
                (media_id, past.isoformat(sep=" ")),
            )
        hits = notifications.list_anniversaries(self.conn, on_date=target.date().isoformat())
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["action"], "rated")
        self.assertEqual(hits[0]["years_ago"], 3)


class JournalMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def _insert_journal_entry(self, media_id, entry_date=None, created_at=None, title="Memory"):
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO journal_entries (media_id, title, content, entry_date, created_at)
                VALUES (?, ?, 'Some content', ?, COALESCE(?, datetime('now')))
                """,
                (media_id, title, entry_date, created_at),
            )

    def test_finds_entry_from_previous_year_on_entry_date(self):
        media_id = insert_media(self.conn, title="Whisper of the Heart")
        target = datetime(2026, 5, 1)
        past = target.replace(year=2022)
        self._insert_journal_entry(media_id, entry_date=past.date().isoformat(), title="First watch")
        hits = notifications.list_journal_memories(self.conn, on_date=target.date().isoformat())
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["years_ago"], 4)
        self.assertEqual(hits[0]["title"], "First watch")
        self.assertEqual(hits[0]["media_title"], "Whisper of the Heart")

    def test_falls_back_to_created_at_when_entry_date_is_null(self):
        media_id = insert_media(self.conn, title="No Explicit Date")
        target = datetime(2026, 6, 15)
        past = target.replace(year=2025)
        self._insert_journal_entry(media_id, entry_date=None, created_at=past.isoformat(sep=" "))
        hits = notifications.list_journal_memories(self.conn, on_date=target.date().isoformat())
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["years_ago"], 1)

    def test_ignores_entries_outside_the_window(self):
        media_id = insert_media(self.conn, title="Far Off Entry")
        target = datetime(2026, 5, 1)
        far = target.replace(year=2022) - timedelta(days=30)
        self._insert_journal_entry(media_id, entry_date=far.date().isoformat())
        hits = notifications.list_journal_memories(self.conn, on_date=target.date().isoformat(), window_days=3)
        self.assertEqual(hits, [])

    def test_ignores_this_years_own_entries(self):
        media_id = insert_media(self.conn, title="Fresh Entry")
        self._insert_journal_entry(media_id, entry_date=datetime.now().date().isoformat())
        hits = notifications.list_journal_memories(self.conn)
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
