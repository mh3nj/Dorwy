import unittest

from dorwy.bookmarks.service import (
    add_bookmark,
    list_all_bookmarks,
    list_bookmarks,
    list_continue_bookmarks,
    touch_bookmark,
)
from tests.helpers import insert_media, temp_library


class TestBookmarks(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="The Wire")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_add_bookmark_stores_timestamp_and_note(self):
        bookmark = add_bookmark(self.conn, self.media_id, 1830, note="Great scene")
        self.assertEqual(bookmark["timestamp_seconds"], 1830)
        self.assertEqual(bookmark["note"], "Great scene")

    def test_add_bookmark_notifies(self):
        from dorwy.notifications.service import list_notifications

        add_bookmark(self.conn, self.media_id, 1830, name="Great scene")
        feed = list_notifications(self.conn)
        self.assertTrue(any(n["category"] == "bookmarks" for n in feed))

    def test_media_can_have_multiple_bookmarks(self):
        add_bookmark(self.conn, self.media_id, 100)
        add_bookmark(self.conn, self.media_id, 200)
        self.assertEqual(len(list_bookmarks(self.conn, self.media_id)), 2)

    def test_only_one_continue_marker_per_media(self):
        first = add_bookmark(self.conn, self.media_id, 100, is_continue_marker=True)
        second = add_bookmark(self.conn, self.media_id, 500, is_continue_marker=True)

        bookmarks = {b["id"]: b for b in list_bookmarks(self.conn, self.media_id)}
        self.assertEqual(bookmarks[first["id"]]["is_continue_marker"], 0)
        self.assertEqual(bookmarks[second["id"]]["is_continue_marker"], 1)

    def test_continue_marker_is_scoped_per_media(self):
        other_media_id = insert_media(self.conn, title="Chernobyl")
        add_bookmark(self.conn, self.media_id, 100, is_continue_marker=True)
        add_bookmark(self.conn, other_media_id, 50, is_continue_marker=True)

        continues = list_continue_bookmarks(self.conn)
        self.assertEqual({c["media_id"] for c in continues}, {self.media_id, other_media_id})

    def test_touch_bookmark_updates_last_accessed(self):
        bookmark = add_bookmark(self.conn, self.media_id, 100, is_continue_marker=True)
        self.assertIsNone(bookmark["last_accessed_at"])

        touched = touch_bookmark(self.conn, bookmark["id"])
        self.assertIsNotNone(touched["last_accessed_at"])

    def test_touch_unknown_bookmark_raises(self):
        with self.assertRaises(ValueError):
            touch_bookmark(self.conn, 9999)

    def test_list_all_bookmarks_spans_every_media_item(self):
        other_media_id = insert_media(self.conn, title="Chernobyl")
        add_bookmark(self.conn, self.media_id, 100)
        add_bookmark(self.conn, other_media_id, 50)

        all_bookmarks = list_all_bookmarks(self.conn)
        self.assertEqual({b["media_id"] for b in all_bookmarks}, {self.media_id, other_media_id})


if __name__ == "__main__":
    unittest.main()
