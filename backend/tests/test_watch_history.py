import unittest

from dorwy.timeline.service import list_timeline
from dorwy.watch_history.service import get_watch_history, list_recently_watched, record_watch_session
from tests.helpers import insert_media, temp_library


class TestWatchHistory(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="The Sopranos")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_record_session_stores_the_row(self):
        session = record_watch_session(self.conn, self.media_id, started_at="2026-01-01T20:00:00")
        self.assertEqual(session["media_id"], self.media_id)

    def test_sessions_are_never_overwritten(self):
        record_watch_session(self.conn, self.media_id, started_at="2026-01-01T20:00:00")
        record_watch_session(self.conn, self.media_id, started_at="2026-01-02T20:00:00")
        self.assertEqual(len(get_watch_history(self.conn, self.media_id)), 2)

    def test_high_completion_records_a_milestone_on_the_timeline(self):
        record_watch_session(
            self.conn, self.media_id, started_at="2026-01-01T20:00:00", completion_percentage=95.0
        )
        events = list_timeline(self.conn, self.media_id)
        self.assertEqual([e["event_type"] for e in events], ["milestone"])

    def test_low_completion_does_not_record_a_milestone(self):
        record_watch_session(
            self.conn, self.media_id, started_at="2026-01-01T20:00:00", completion_percentage=10.0
        )
        self.assertEqual(list_timeline(self.conn, self.media_id), [])

    def test_list_recently_watched_returns_one_row_per_media(self):
        other_media_id = insert_media(self.conn, title="Fargo")
        record_watch_session(self.conn, self.media_id, started_at="2026-01-01T20:00:00")
        record_watch_session(self.conn, self.media_id, started_at="2026-01-03T20:00:00")
        record_watch_session(self.conn, other_media_id, started_at="2026-01-02T20:00:00")

        recent = list_recently_watched(self.conn)
        self.assertEqual(len(recent), 2)
        mine = next(r for r in recent if r["media_id"] == self.media_id)
        self.assertEqual(mine["started_at"], "2026-01-03T20:00:00")

    def test_occurred_at_backdates_the_history_entries(self):
        record_watch_session(
            self.conn, self.media_id, started_at="2019-03-10T20:00:00", completion_percentage=100.0,
            occurred_at="2019-03-10 20:00:00",
        )
        rows = self.conn.execute(
            "SELECT action, created_at FROM history WHERE media_id = ? ORDER BY id", (self.media_id,)
        ).fetchall()
        actions = {row["action"]: row["created_at"] for row in rows}
        self.assertEqual(actions["watched"], "2019-03-10 20:00:00")
        self.assertEqual(actions["completed"], "2019-03-10 20:00:00")

    def test_omitting_occurred_at_still_defaults_to_now(self):
        record_watch_session(self.conn, self.media_id, started_at="2026-01-01T20:00:00")
        row = self.conn.execute(
            "SELECT created_at FROM history WHERE media_id = ? AND action = 'watched'", (self.media_id,)
        ).fetchone()
        self.assertNotEqual(row["created_at"], "2019-03-10 20:00:00")


if __name__ == "__main__":
    unittest.main()
