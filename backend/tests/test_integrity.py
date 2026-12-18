import tempfile
import unittest
from pathlib import Path

from dorwy.metadata.integrity import list_missing_media, verify_media_files
from tests.helpers import insert_media, temp_library


class IntegrityScanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self._tmp_media = tempfile.TemporaryDirectory()
        self.media_dir = Path(self._tmp_media.name)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()
        self._tmp_media.cleanup()

    def _add_file_ref(self, media_id: int, filename: str) -> Path:
        path = self.media_dir / filename
        path.write_bytes(b"fake")
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path) VALUES (?, ?)",
            (media_id, str(path)),
        )
        self.conn.commit()
        return path

    def test_existing_files_are_not_flagged(self) -> None:
        media_id = insert_media(self.conn)
        self._add_file_ref(media_id, "movie.mkv")

        report = verify_media_files(self.conn)
        self.assertEqual(report["newly_missing_media_ids"], [])
        self.assertEqual(list_missing_media(self.conn), [])

    def test_deleted_file_is_flagged_missing(self) -> None:
        media_id = insert_media(self.conn)
        path = self._add_file_ref(media_id, "movie.mkv")
        path.unlink()

        report = verify_media_files(self.conn)
        self.assertEqual(report["newly_missing_media_ids"], [media_id])

        missing = list_missing_media(self.conn)
        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0]["id"], media_id)

    def test_restored_file_clears_missing_flag(self) -> None:
        media_id = insert_media(self.conn)
        path = self._add_file_ref(media_id, "movie.mkv")
        path.unlink()
        verify_media_files(self.conn)

        path.write_bytes(b"restored")
        report = verify_media_files(self.conn)
        self.assertEqual(report["recovered_media_ids"], [media_id])
        self.assertEqual(list_missing_media(self.conn), [])

    def test_rerunning_does_not_reflag_already_missing(self) -> None:
        media_id = insert_media(self.conn)
        path = self._add_file_ref(media_id, "movie.mkv")
        path.unlink()

        first = verify_media_files(self.conn)
        second = verify_media_files(self.conn)
        self.assertEqual(first["newly_missing_media_ids"], [media_id])
        self.assertEqual(second["newly_missing_media_ids"], [])


if __name__ == "__main__":
    unittest.main()
