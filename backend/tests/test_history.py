import unittest

from dorwy.history.service import list_history_for_media, list_recent_history
from dorwy.library.service import toggle_favorite
from dorwy.notes.service import add_note
from tests.helpers import insert_media, temp_library


class TestHistory(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Twin Peaks")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_no_history_before_any_action(self):
        # insert_media is a raw test helper (unlike the real scanner),
        # so it deliberately writes no history of its own.
        self.assertEqual(list_history_for_media(self.conn, self.media_id), [])

    def test_actions_accumulate_without_erasing_earlier_ones(self):
        toggle_favorite(self.conn, self.media_id)
        add_note(self.conn, self.media_id, "Great show")

        entries = list_history_for_media(self.conn, self.media_id)
        self.assertEqual({e["action"] for e in entries}, {"favorited", "commented"})
        self.assertEqual(len(entries), 2)

    def test_list_recent_history_spans_the_whole_library(self):
        other_media_id = insert_media(self.conn, title="Fargo")
        toggle_favorite(self.conn, self.media_id)
        toggle_favorite(self.conn, other_media_id)

        recent = list_recent_history(self.conn)
        self.assertEqual(len(recent), 2)
        self.assertEqual({e["media_id"] for e in recent}, {self.media_id, other_media_id})

    def test_list_recent_history_includes_media_title(self):
        toggle_favorite(self.conn, self.media_id)
        recent = list_recent_history(self.conn)
        self.assertTrue(all(e["title"] == "Twin Peaks" for e in recent))


if __name__ == "__main__":
    unittest.main()
