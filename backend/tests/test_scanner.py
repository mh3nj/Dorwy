import tempfile
import unittest
from pathlib import Path

from dorwy.library.scanner import clean_title_from_filename, scan_folder
from tests.helpers import temp_library


class TestCleanTitle(unittest.TestCase):
    def test_dots_and_underscores_become_spaces(self):
        self.assertEqual(
            clean_title_from_filename("The.Matrix_1999.mkv"),
            "The Matrix 1999",
        )

    def test_collapses_repeated_separators(self):
        self.assertEqual(clean_title_from_filename("Some___Movie...mkv"), "Some Movie")


class TestScanFolder(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp_db = temp_library()
        self._tmp_media = tempfile.TemporaryDirectory()
        self.media_dir = Path(self._tmp_media.name)

        (self.media_dir / "The.Matrix.1999.mkv").write_bytes(b"fake video bytes")
        (self.media_dir / "Inception.2010.mkv").write_bytes(b"fake video bytes 2")
        (self.media_dir / "poster.jpg").write_bytes(b"not a video")
        (self.media_dir / "readme.txt").write_text("not a video either")

        subdir = self.media_dir / "Extras"
        subdir.mkdir()
        (subdir / "Behind.The.Scenes.mp4").write_bytes(b"fake video 3")

    def tearDown(self):
        self.conn.close()
        self._tmp_db.cleanup()
        self._tmp_media.cleanup()

    def test_scan_finds_only_supported_files(self):
        result = scan_folder(self.conn, self.media_dir, media_type="movie")
        self.assertEqual(result.added, 3)
        self.assertEqual(result.scanned, 3)
        self.assertEqual(result.skipped_unsupported, 2)  # poster.jpg + readme.txt

    def test_reimporting_trashed_folder_restores_items(self):
        """Remove a folder (its items go to Trash), then re-import it:
        the items must come BACK instead of being silently skipped —
        this was the bug that made re-imported music look broken."""
        first = scan_folder(self.conn, self.media_dir, media_type="movie")
        self.assertEqual(first.added, 3)

        for media_id in first.added_media_ids:
            self.conn.execute(
                "UPDATE media SET trashed_at = datetime('now') WHERE id = ?", (media_id,)
            )
        self.conn.commit()

        second = scan_folder(self.conn, self.media_dir, media_type="movie")
        self.assertEqual(second.added, 0)  # nothing new — same files
        self.assertEqual(second.restored_count, 3)
        for media_id in first.added_media_ids:
            row = self.conn.execute(
                "SELECT trashed_at FROM media WHERE id = ?", (media_id,)
            ).fetchone()
            self.assertIsNone(row["trashed_at"])

    def test_scan_creates_media_and_file_rows(self):
        scan_folder(self.conn, self.media_dir, media_type="movie")
        titles = {
            row["title"]
            for row in self.conn.execute("SELECT title FROM media").fetchall()
        }
        self.assertIn("The Matrix 1999", titles)
        self.assertIn("Inception 2010", titles)

        file_count = self.conn.execute("SELECT COUNT(*) FROM media_files").fetchone()[0]
        self.assertEqual(file_count, 3)

    def test_rescan_is_idempotent(self):
        first = scan_folder(self.conn, self.media_dir, media_type="movie")
        second = scan_folder(self.conn, self.media_dir, media_type="movie")

        self.assertEqual(first.added, 3)
        self.assertEqual(second.added, 0)
        self.assertEqual(second.skipped_existing, 3)

        media_count = self.conn.execute("SELECT COUNT(*) FROM media").fetchone()[0]
        self.assertEqual(media_count, 3)

    def test_scan_records_history(self):
        result = scan_folder(self.conn, self.media_dir, media_type="movie")
        history_count = self.conn.execute(
            "SELECT COUNT(*) FROM history WHERE action = 'added'"
        ).fetchone()[0]
        self.assertEqual(history_count, len(result.added_media_ids))

    def test_scan_guesses_release_year_with_guessed_confidence(self):
        scan_folder(self.conn, self.media_dir, media_type="movie")
        row = self.conn.execute(
            "SELECT id, release_date FROM media WHERE title = 'The Matrix 1999'"
        ).fetchone()
        self.assertEqual(row["release_date"], "1999-01-01")

        state = self.conn.execute(
            "SELECT confidence, owner FROM field_metadata WHERE media_id = ? AND field_name = 'release_date'",
            (row["id"],),
        ).fetchone()
        self.assertEqual(state["confidence"], "guessed")
        self.assertEqual(state["owner"], "importer")

    def test_scan_reclassifies_episodes_under_tv_series_hint(self):
        tv_dir = Path(tempfile.mkdtemp())
        (tv_dir / "Breaking.Bad.S01E01.mkv").write_bytes(b"x")
        try:
            scan_folder(self.conn, tv_dir, media_type="tv_series")
            row = self.conn.execute(
                "SELECT media_type, sort_order FROM media WHERE title LIKE 'Breaking Bad%'"
            ).fetchone()
            self.assertEqual(row["media_type"], "tv_episode")
            self.assertEqual(row["sort_order"], 1)
        finally:
            for f in tv_dir.iterdir():
                f.unlink()
            tv_dir.rmdir()

    def test_unknown_hint_scans_both_video_and_audio_and_counts_unknowns(self):
        mixed_dir = Path(tempfile.mkdtemp())
        (mixed_dir / "mystery_video.mkv").write_bytes(b"x")
        (mixed_dir / "mystery_song.mp3").write_bytes(b"y")
        try:
            result = scan_folder(self.conn, mixed_dir, media_type="unknown")
            self.assertEqual(result.added, 2)
            self.assertEqual(result.unknown_count, 2)
        finally:
            for f in mixed_dir.iterdir():
                f.unlink()
            mixed_dir.rmdir()

    def test_scan_that_adds_media_notifies_import_finished_and_artwork_missing(self):
        from dorwy.notifications.service import list_notifications

        movie_dir = Path(tempfile.mkdtemp())
        (movie_dir / "A.Movie.2020.mkv").write_bytes(b"x")
        try:
            scan_folder(self.conn, movie_dir, media_type="movie")
        finally:
            for f in movie_dir.iterdir():
                f.unlink()
            movie_dir.rmdir()

        categories = {n["category"] for n in list_notifications(self.conn)}
        self.assertIn("import_finished", categories)
        self.assertIn("artwork_missing", categories)

    def test_scan_with_unknowns_notifies_metadata_review(self):
        from dorwy.notifications.service import list_notifications

        mystery_dir = Path(tempfile.mkdtemp())
        (mystery_dir / "mystery_video.mkv").write_bytes(b"x")
        try:
            scan_folder(self.conn, mystery_dir, media_type="unknown")
        finally:
            for f in mystery_dir.iterdir():
                f.unlink()
            mystery_dir.rmdir()

        categories = {n["category"] for n in list_notifications(self.conn)}
        self.assertIn("metadata_review", categories)

    def test_scan_that_adds_nothing_stays_quiet(self):
        from dorwy.notifications.service import list_notifications

        empty_dir = Path(tempfile.mkdtemp())
        try:
            result = scan_folder(self.conn, empty_dir, media_type="movie")
            self.assertEqual(result.added, 0)
        finally:
            empty_dir.rmdir()

        self.assertEqual(list_notifications(self.conn), [])


if __name__ == "__main__":
    unittest.main()
