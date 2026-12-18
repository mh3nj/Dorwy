import unittest

from dorwy.bookmarks.service import add_bookmark
from dorwy.library.service import toggle_favorite, toggle_pinned
from dorwy.notes.service import add_note
from dorwy.ratings.service import add_rating
from dorwy.stats.service import get_library_stats
from tests.helpers import insert_media, temp_library


class TestStats(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_empty_library_reports_zeroes(self):
        stats = get_library_stats(self.conn)
        self.assertEqual(stats["total_media"], 0)
        self.assertEqual(stats["media_by_type"], {})
        self.assertIsNone(stats["average_rating"])

    def test_counts_reflect_real_activity(self):
        movie_id = insert_media(self.conn, title="Heat", media_type="movie")
        insert_media(self.conn, title="Arcane", media_type="tv_series")

        toggle_favorite(self.conn, movie_id)
        toggle_pinned(self.conn, movie_id)
        add_note(self.conn, movie_id, "Great heist film")
        add_rating(self.conn, movie_id, overall=9)
        add_bookmark(self.conn, movie_id, 100)

        stats = get_library_stats(self.conn)
        self.assertEqual(stats["total_media"], 2)
        self.assertEqual(stats["media_by_type"], {"movie": 1, "tv_series": 1})
        self.assertEqual(stats["total_favorites"], 1)
        self.assertEqual(stats["total_pinned"], 1)
        self.assertEqual(stats["total_notes"], 1)
        self.assertEqual(stats["total_ratings"], 1)
        self.assertEqual(stats["average_rating"], 9.0)
        self.assertEqual(stats["total_bookmarks"], 1)

    def test_hidden_media_is_excluded_from_totals(self):
        media_id = insert_media(self.conn, title="Hidden Movie")
        self.conn.execute("UPDATE media SET hidden = 1 WHERE id = ?", (media_id,))
        self.conn.commit()

        stats = get_library_stats(self.conn)
        self.assertEqual(stats["total_media"], 0)

    def test_trashed_media_is_excluded_from_all_totals(self):
        """Removing an imported folder trashes its items — they must
        vanish from every total and the storage rollup immediately
        (the Statistics page never caches, so this is what the user
        sees the moment they reopen it)."""
        from dorwy.library.service import trash_media

        keep_id = insert_media(self.conn, title="Keep")
        trash_id = insert_media(self.conn, title="Trashed")
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path, relative_path, file_size) VALUES (?, ?, ?, ?)",
            (trash_id, "C:\\x\\gone.mkv", None, 1000),
        )
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path, relative_path, file_size) VALUES (?, ?, ?, ?)",
            (keep_id, "C:\\x\\here.mkv", None, 500),
        )
        add_rating(self.conn, trash_id, overall=8)
        add_note(self.conn, trash_id, "note on trashed item")
        self.conn.commit()

        trash_media(self.conn, trash_id)

        stats = get_library_stats(self.conn)
        self.assertEqual(stats["total_media"], 1)
        self.assertEqual(stats["media_by_type"], {"movie": 1})
        self.assertEqual(stats["total_files"], 1)
        self.assertEqual(stats["total_file_size_bytes"], 500)
        self.assertEqual(stats["total_ratings"], 0)
        self.assertEqual(stats["total_notes"], 0)
        self.assertEqual(stats["total_watch_sessions"], 0)


if __name__ == "__main__":
    unittest.main()
