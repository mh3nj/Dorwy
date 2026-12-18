import unittest

from dorwy.metadata.duplicates import find_possible_duplicates
from tests.helpers import insert_media, temp_library


class DuplicateDetectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_no_duplicates_when_titles_differ(self) -> None:
        insert_media(self.conn, title="Movie A")
        insert_media(self.conn, title="Movie B")
        self.assertEqual(find_possible_duplicates(self.conn), [])

    def test_same_title_and_type_flagged(self) -> None:
        insert_media(self.conn, title="The Matrix", media_type="movie")
        insert_media(self.conn, title="the matrix", media_type="movie")

        duplicates = find_possible_duplicates(self.conn)
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(len(duplicates[0]["items"]), 2)

    def test_same_title_different_media_type_not_flagged(self) -> None:
        insert_media(self.conn, title="Twilight", media_type="movie")
        insert_media(self.conn, title="Twilight", media_type="music")
        self.assertEqual(find_possible_duplicates(self.conn), [])

    def test_hidden_and_archived_items_excluded(self) -> None:
        first = insert_media(self.conn, title="Dup")
        insert_media(self.conn, title="Dup")
        self.conn.execute("UPDATE media SET hidden = 1 WHERE id = ?", (first,))
        self.conn.commit()

        duplicates = find_possible_duplicates(self.conn)
        self.assertEqual(duplicates, [])


if __name__ == "__main__":
    unittest.main()
