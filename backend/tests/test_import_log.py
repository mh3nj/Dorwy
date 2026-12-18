import tempfile
import unittest
from pathlib import Path

from dorwy.library.scanner import scan_folder
from dorwy.metadata.import_log import list_import_runs
from tests.helpers import temp_library


class ImportLogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self._tmp_media = tempfile.TemporaryDirectory()
        self.media_dir = Path(self._tmp_media.name)
        (self.media_dir / "Movie.One.2020.mkv").write_bytes(b"a")
        (self.media_dir / "Movie.Two.2021.mkv").write_bytes(b"b")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()
        self._tmp_media.cleanup()

    def test_scan_creates_an_import_run_report(self) -> None:
        result = scan_folder(self.conn, self.media_dir, media_type="movie")
        self.assertIsNotNone(result.import_run_id)

        runs = list_import_runs(self.conn)
        self.assertEqual(len(runs), 1)
        run = runs[0]
        self.assertEqual(run["added_count"], 2)
        self.assertEqual(run["scanned_count"], 2)
        self.assertIsNotNone(run["finished_at"])
        self.assertEqual(run["source_path"], str(self.media_dir.resolve()))

    def test_multiple_scans_are_all_logged_most_recent_first(self) -> None:
        scan_folder(self.conn, self.media_dir, media_type="movie")
        scan_folder(self.conn, self.media_dir, media_type="movie")  # idempotent rescan

        runs = list_import_runs(self.conn)
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[0]["added_count"], 0)  # most recent: everything already existed
        self.assertEqual(runs[1]["added_count"], 2)


if __name__ == "__main__":
    unittest.main()
