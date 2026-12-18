import unittest
from pathlib import Path

from dorwy.library.service import (
    count_media,
    get_media,
    list_media,
    list_trash,
    purge_all_trashed_media,
    purge_trashed_media,
    rename_media,
    restore_media,
    set_completed,
    toggle_favorite,
    toggle_pinned,
    trash_media,
)
from tests.helpers import insert_media, temp_library


class TestLibraryService(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_toggle_favorite_flips_and_records_history(self):
        media_id = insert_media(self.conn)
        toggled_on = toggle_favorite(self.conn, media_id)
        self.assertEqual(toggled_on["favorite"], 1)

        toggled_off = toggle_favorite(self.conn, media_id)
        self.assertEqual(toggled_off["favorite"], 0)

        actions = [
            row["action"]
            for row in self.conn.execute(
                "SELECT action FROM history WHERE media_id = ? ORDER BY id", (media_id,)
            ).fetchall()
        ]
        self.assertEqual(actions, ["favorited", "unfavorited"])

    def test_toggle_pinned_flips_value(self):
        media_id = insert_media(self.conn)
        self.assertEqual(toggle_pinned(self.conn, media_id)["pinned"], 1)
        self.assertEqual(toggle_pinned(self.conn, media_id)["pinned"], 0)

    def test_set_completed_records_history_only_when_completed(self):
        media_id = insert_media(self.conn)
        set_completed(self.conn, media_id, True)
        set_completed(self.conn, media_id, False)

        completed_events = self.conn.execute(
            "SELECT COUNT(*) FROM history WHERE media_id = ? AND action = 'completed'",
            (media_id,),
        ).fetchone()[0]
        self.assertEqual(completed_events, 1)

    def test_list_media_filters_by_type_and_favorite(self):
        movie_id = insert_media(self.conn, title="A Movie", media_type="movie")
        insert_media(self.conn, title="A Song", media_type="music")
        toggle_favorite(self.conn, movie_id)

        movies = list_media(self.conn, media_type="movie")
        self.assertEqual(len(movies), 1)
        self.assertEqual(movies[0]["title"], "A Movie")

        favorites = list_media(self.conn, favorite_only=True)
        self.assertEqual(len(favorites), 1)
        self.assertEqual(favorites[0]["id"], movie_id)

    def test_list_media_rating_filters_and_ranking_sort(self):
        high = insert_media(self.conn, title="Ten Out Of Ten")
        mid = insert_media(self.conn, title="Middle Of The Road")
        unrated = insert_media(self.conn, title="Never Rated")
        self.conn.executemany(
            "INSERT INTO ratings (media_id, overall) VALUES (?, ?)",
            [(high, 9.5), (mid, 6.0)],
        )
        self.conn.execute("UPDATE media SET current_rating = 9.5 WHERE id = ?", (high,))
        self.conn.execute("UPDATE media SET current_rating = 6.0 WHERE id = ?", (mid,))
        self.conn.commit()

        ranked = list_media(self.conn, order_by="current_rating")
        self.assertEqual([row["id"] for row in ranked], [high, mid, unrated])

        rated_only = list_media(self.conn, order_by="current_rating", min_rating=0)
        self.assertEqual({row["id"] for row in rated_only}, {high, mid})

        great_only = list_media(self.conn, min_rating=8)
        self.assertEqual([row["id"] for row in great_only], [high])

        mid_range = list_media(self.conn, min_rating=5, max_rating=8)
        self.assertEqual([row["id"] for row in mid_range], [mid])

    def test_count_media_matches_list_filters(self):
        insert_media(self.conn, title="One", media_type="movie")
        insert_media(self.conn, title="Two", media_type="movie")
        insert_media(self.conn, title="Three", media_type="music")
        hidden = insert_media(self.conn, title="Hidden", media_type="movie")
        self.conn.execute("UPDATE media SET hidden = 1 WHERE id = ?", (hidden,))
        self.conn.commit()

        self.assertEqual(count_media(self.conn), 3)
        self.assertEqual(count_media(self.conn, media_type="movie"), 2)
        self.assertEqual(count_media(self.conn, media_type="music"), 1)

        # Paged listing + count agree: page 1 holds pageSize rows, the
        # count reports everything behind the same filters.
        self.assertEqual(len(list_media(self.conn, media_type="movie", limit=1, offset=0)), 1)
        self.assertEqual(count_media(self.conn, media_type="movie"), 2)

    def test_count_media_respects_rating_filters(self):
        rated = insert_media(self.conn, title="Rated")
        insert_media(self.conn, title="Unrated")
        self.conn.execute("UPDATE media SET current_rating = 7 WHERE id = ?", (rated,))
        self.conn.commit()

        self.assertEqual(count_media(self.conn, min_rating=0), 1)
        self.assertEqual(count_media(self.conn, min_rating=8), 0)

    def test_list_media_order_by_imported_at_is_newest_first(self):
        insert_media(self.conn, title="First")
        insert_media(self.conn, title="Second")

        results = list_media(self.conn, order_by="imported_at")
        self.assertEqual(results[0]["title"], "Second")

    def test_list_media_rejects_unknown_order_by(self):
        with self.assertRaises(ValueError):
            list_media(self.conn, order_by="'; DROP TABLE media; --")


class TestRenameMedia(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Working Title")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_rename_updates_title_and_sort_title(self):
        result = rename_media(self.conn, self.media_id, "Final Title")
        self.assertEqual(result["title"], "Final Title")
        self.assertEqual(result["sort_title"], "final title")

    def test_rename_records_history(self):
        rename_media(self.conn, self.media_id, "Final Title")
        row = self.conn.execute(
            "SELECT action, details_json FROM history WHERE media_id = ? AND action = 'renamed'",
            (self.media_id,),
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertIn("Working Title", row["details_json"])
        self.assertIn("Final Title", row["details_json"])

    def test_renaming_to_the_same_title_does_not_log_history(self):
        rename_media(self.conn, self.media_id, "Working Title")
        count = self.conn.execute(
            "SELECT COUNT(*) FROM history WHERE media_id = ? AND action = 'renamed'", (self.media_id,)
        ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_empty_title_is_rejected(self):
        with self.assertRaises(ValueError):
            rename_media(self.conn, self.media_id, "   ")


class TestTrashAndRestore(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Doomed Movie")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_trashing_removes_it_from_list_media(self):
        trash_media(self.conn, self.media_id)
        results = list_media(self.conn)
        self.assertNotIn(self.media_id, [row["id"] for row in results])

    def test_trashing_does_not_touch_hidden(self):
        result = trash_media(self.conn, self.media_id)
        self.assertEqual(result["hidden"], 0)
        self.assertIsNotNone(result["trashed_at"])

    def test_trashed_item_appears_in_list_trash(self):
        trash_media(self.conn, self.media_id)
        trashed = list_trash(self.conn)
        self.assertEqual([row["id"] for row in trashed], [self.media_id])

    def test_restore_brings_it_back(self):
        trash_media(self.conn, self.media_id)
        restore_media(self.conn, self.media_id)
        results = list_media(self.conn)
        self.assertIn(self.media_id, [row["id"] for row in results])
        self.assertEqual(list_trash(self.conn), [])

    def test_trash_and_restore_record_history(self):
        trash_media(self.conn, self.media_id)
        restore_media(self.conn, self.media_id)
        actions = [
            row["action"]
            for row in self.conn.execute(
                "SELECT action FROM history WHERE media_id = ? ORDER BY id", (self.media_id,)
            ).fetchall()
        ]
        self.assertIn("trashed", actions)
        self.assertIn("restored", actions)

    def test_trashing_twice_is_idempotent(self):
        first = trash_media(self.conn, self.media_id)
        second = trash_media(self.conn, self.media_id)
        self.assertEqual(first["trashed_at"], second["trashed_at"])

    def test_purge_requires_trashing_first(self):
        with self.assertRaises(ValueError):
            purge_trashed_media(self.conn, self.media_id)

    def test_purge_permanently_deletes(self):
        trash_media(self.conn, self.media_id)
        purge_trashed_media(self.conn, self.media_id)
        self.assertIsNone(get_media(self.conn, self.media_id))

    def test_purge_database_only_keeps_files_on_disk(self):
        """The default purge scope: rows go, files stay — re-importing
        the folder later brings the item back."""
        file_path = Path(self._tmp.name) / "movie.mkv"
        file_path.write_bytes(b"x" * 10)
        media_id = insert_media(self.conn, title="Kept On Disk")
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path, file_size) VALUES (?, ?, ?)",
            (media_id, str(file_path), 10),
        )
        self.conn.commit()

        trash_media(self.conn, media_id)
        result = purge_trashed_media(self.conn, media_id, delete_files=False)

        self.assertIsNone(get_media(self.conn, media_id))
        self.assertEqual(result["files_deleted"], 0)
        self.assertTrue(file_path.exists())

    def test_purge_with_files_sends_files_to_recycle_bin(self):
        """delete_files=True: tracked files are deleted from disk. With
        send2trash available that means the Recycle Bin — the file is
        gone from its original location either way."""
        file_path = Path(self._tmp.name) / "gone.mkv"
        file_path.write_bytes(b"y" * 10)
        media_id = insert_media(self.conn, title="Gone For Good")
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path, file_size) VALUES (?, ?, ?)",
            (media_id, str(file_path), 10),
        )
        self.conn.commit()

        trash_media(self.conn, media_id)
        result = purge_trashed_media(self.conn, media_id, delete_files=True)

        self.assertIsNone(get_media(self.conn, media_id))
        self.assertEqual(result["files_deleted"], 1)
        self.assertFalse(file_path.exists())

    def test_purge_with_files_survives_already_gone_file(self):
        """A file that vanished outside Dorwy must not fail the purge —
        the database row still goes."""
        file_path = Path(self._tmp.name) / "vanished.mkv"
        media_id = insert_media(self.conn, title="Vanished")
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path, file_size) VALUES (?, ?, ?)",
            (media_id, str(file_path), 10),
        )
        self.conn.commit()

        trash_media(self.conn, media_id)
        result = purge_trashed_media(self.conn, media_id, delete_files=True)

        self.assertIsNone(get_media(self.conn, media_id))
        self.assertEqual(result["files_deleted"], 0)
        self.assertEqual(result["file_errors"], [])

    def test_purge_all_database_only_clears_every_trashed_item(self):
        """Empty trash, Dorwy-only scope: all trashed items leave the
        database, non-trashed items and disk files are untouched."""
        keep_path = Path(self._tmp.name) / "kept.mkv"
        keep_path.write_bytes(b"k" * 10)
        gone_path = Path(self._tmp.name) / "gone.mkv"
        gone_path.write_bytes(b"g" * 10)

        keep_id = insert_media(self.conn, title="Keep Me")
        gone_id = insert_media(self.conn, title="Gone")
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path, file_size) VALUES (?, ?, ?)",
            (keep_id, str(keep_path), 10),
        )
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path, file_size) VALUES (?, ?, ?)",
            (gone_id, str(gone_path), 10),
        )
        self.conn.commit()
        trash_media(self.conn, gone_id)

        result = purge_all_trashed_media(self.conn, delete_files=False)

        self.assertEqual(result["purged_count"], 1)
        self.assertEqual(result["purged_media_ids"], [gone_id])
        self.assertIsNotNone(get_media(self.conn, keep_id))
        self.assertIsNone(get_media(self.conn, gone_id))
        self.assertEqual(result["files_deleted"], 0)
        self.assertTrue(gone_path.exists())  # files untouched in this scope

    def test_purge_all_with_files_sends_every_tracked_file_to_recycle_bin(self):
        gone_a = Path(self._tmp.name) / "a.mkv"
        gone_a.write_bytes(b"a" * 10)
        gone_b = Path(self._tmp.name) / "b.mkv"
        gone_b.write_bytes(b"b" * 10)

        id_a = insert_media(self.conn, title="A")
        id_b = insert_media(self.conn, title="B")
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path, file_size) VALUES (?, ?, ?)",
            (id_a, str(gone_a), 10),
        )
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path, file_size) VALUES (?, ?, ?)",
            (id_b, str(gone_b), 10),
        )
        self.conn.commit()
        trash_media(self.conn, id_a)
        trash_media(self.conn, id_b)

        result = purge_all_trashed_media(self.conn, delete_files=True)

        self.assertEqual(result["purged_count"], 2)
        self.assertEqual(result["files_deleted"], 2)
        self.assertFalse(gone_a.exists())
        self.assertFalse(gone_b.exists())

    def test_purge_all_on_empty_trash_is_a_clean_noop(self):
        result = purge_all_trashed_media(self.conn, delete_files=True)
        self.assertEqual(result["purged_count"], 0)
        self.assertEqual(result["files_deleted"], 0)
        self.assertEqual(result["file_errors"], [])


if __name__ == "__main__":
    unittest.main()
