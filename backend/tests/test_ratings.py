import unittest

from dorwy.library.service import get_media
from dorwy.ratings.service import add_rating, get_latest_rating, get_rating_history
from tests.helpers import insert_media, temp_library


class TestRatings(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_add_rating_updates_cached_snapshot(self):
        add_rating(self.conn, self.media_id, overall=9, story=8, comment="Loved it")
        media = get_media(self.conn, self.media_id)
        self.assertEqual(media["current_rating"], 9)

    def test_changing_rating_never_overwrites_history(self):
        add_rating(self.conn, self.media_id, overall=6)
        add_rating(self.conn, self.media_id, overall=9)

        history = get_rating_history(self.conn, self.media_id)
        self.assertEqual(len(history), 2)

        media = get_media(self.conn, self.media_id)
        self.assertEqual(media["current_rating"], 9)

    def test_get_latest_rating_returns_most_recent(self):
        add_rating(self.conn, self.media_id, overall=6)
        add_rating(self.conn, self.media_id, overall=9, comment="Rewatched, even better")

        latest = get_latest_rating(self.conn, self.media_id)
        self.assertEqual(latest["overall"], 9)
        self.assertEqual(latest["comment"], "Rewatched, even better")

    def test_unknown_rating_field_is_rejected(self):
        with self.assertRaises(ValueError):
            add_rating(self.conn, self.media_id, made_up_field=5)

    def test_rated_at_backdates_both_the_rating_and_its_history_entry(self):
        add_rating(self.conn, self.media_id, overall=8, rated_at="2019-03-10 12:00:00")
        history = get_rating_history(self.conn, self.media_id)
        self.assertEqual(history[0]["rated_at"], "2019-03-10 12:00:00")
        row = self.conn.execute(
            "SELECT created_at FROM history WHERE media_id = ? AND action = 'rated'", (self.media_id,)
        ).fetchone()
        self.assertEqual(row["created_at"], "2019-03-10 12:00:00")

    def test_omitting_rated_at_still_defaults_to_now(self):
        add_rating(self.conn, self.media_id, overall=8)
        row = self.conn.execute(
            "SELECT created_at FROM history WHERE media_id = ? AND action = 'rated'", (self.media_id,)
        ).fetchone()
        self.assertNotEqual(row["created_at"], "2019-03-10 12:00:00")  # sanity: it's a real "now" timestamp


if __name__ == "__main__":
    unittest.main()
