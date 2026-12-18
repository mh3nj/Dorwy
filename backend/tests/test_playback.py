import os
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

from dorwy.playback.service import get_media_files, open_file_in_default_app
from tests.helpers import insert_media, temp_library


def insert_media_file(conn: sqlite3.Connection, media_id: int, absolute_path: str) -> int:
    cursor = conn.execute(
        "INSERT INTO media_files (media_id, absolute_path) VALUES (?, ?)",
        (media_id, absolute_path),
    )
    conn.commit()
    return cursor.lastrowid


class TestGetMediaFiles(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Dune")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_empty_list_for_media_without_files(self):
        self.assertEqual(get_media_files(self.conn, self.media_id), [])

    def test_lists_registered_files_in_insert_order(self):
        insert_media_file(self.conn, self.media_id, "/media/dune/dune.mkv")
        insert_media_file(self.conn, self.media_id, "/media/dune/dune extras.mkv")
        files = get_media_files(self.conn, self.media_id)
        self.assertEqual([f["absolute_path"] for f in files], ["/media/dune/dune.mkv", "/media/dune/dune extras.mkv"])

    def test_files_of_other_media_are_not_listed(self):
        other_id = insert_media(self.conn, title="Arrival")
        insert_media_file(self.conn, other_id, "/media/arrival/arrival.mkv")
        self.assertEqual(get_media_files(self.conn, self.media_id), [])


class TestOpenFileInDefaultApp(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Dune")
        # A real file on disk — the service checks existence before opening.
        self.existing = Path(self._tmp.name) / "dune.mkv"
        self.existing.write_bytes(b"fake media bytes")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_no_files_raises(self):
        with self.assertRaises(ValueError):
            open_file_in_default_app(self.conn, self.media_id)

    def test_unknown_file_id_raises(self):
        insert_media_file(self.conn, self.media_id, str(self.existing))
        with self.assertRaises(ValueError):
            open_file_in_default_app(self.conn, self.media_id, file_id=9999)

    def test_missing_file_on_disk_raises(self):
        insert_media_file(self.conn, self.media_id, str(Path(self._tmp.name) / "gone.mkv"))
        with self.assertRaises(ValueError):
            open_file_in_default_app(self.conn, self.media_id)

    @mock.patch("dorwy.playback.service.subprocess.Popen")
    @mock.patch("dorwy.playback.service.platform.system", return_value="Linux")
    def test_opens_first_file_by_default(self, _system, popen):
        first = insert_media_file(self.conn, self.media_id, str(self.existing))
        insert_media_file(self.conn, self.media_id, str(Path(self._tmp.name) / "second.mkv"))

        result = open_file_in_default_app(self.conn, self.media_id)

        popen.assert_called_once_with(["xdg-open", str(self.existing)])
        self.assertEqual(result["file_id"], first)
        self.assertEqual(result["opened_path"], str(self.existing))

    @mock.patch("dorwy.playback.service.subprocess.Popen")
    @mock.patch("dorwy.playback.service.platform.system", return_value="Linux")
    def test_opens_specific_file_by_id(self, _system, popen):
        insert_media_file(self.conn, self.media_id, str(Path(self._tmp.name) / "first.mkv"))
        second = insert_media_file(self.conn, self.media_id, str(self.existing))

        result = open_file_in_default_app(self.conn, self.media_id, file_id=second)

        popen.assert_called_once_with(["xdg-open", str(self.existing)])
        self.assertEqual(result["file_id"], second)

    @mock.patch("dorwy.playback.service.os.startfile", create=True)
    @mock.patch("dorwy.playback.service.platform.system", return_value="Windows")
    def test_windows_uses_startfile(self, _system, startfile):
        insert_media_file(self.conn, self.media_id, str(self.existing))

        result = open_file_in_default_app(self.conn, self.media_id)

        startfile.assert_called_once_with(str(self.existing))
        self.assertTrue(result["exists"])

    @mock.patch("dorwy.playback.service.subprocess.Popen")
    @mock.patch("dorwy.playback.service.platform.system", return_value="Linux")
    def test_open_appends_history_entry(self, _system, _popen):
        insert_media_file(self.conn, self.media_id, str(self.existing))
        open_file_in_default_app(self.conn, self.media_id)
        action = self.conn.execute(
            "SELECT action FROM history WHERE media_id = ? ORDER BY id DESC LIMIT 1",
            (self.media_id,),
        ).fetchone()
        self.assertEqual(action["action"], "opened_in_default_app")


if __name__ == "__main__":
    unittest.main()
