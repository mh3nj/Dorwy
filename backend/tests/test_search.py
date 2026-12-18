import unittest

from dorwy.notes.service import add_note
from dorwy.search.service import count_search, search
from tests.helpers import insert_media, temp_library


class TestSearch(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_search_finds_media_by_title(self):
        insert_media(self.conn, title="Zzyzx Road Chronicles")
        insert_media(self.conn, title="An Unrelated Documentary")

        results = search(self.conn, "Zzyzx")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Zzyzx Road Chronicles")

    def test_search_finds_media_via_note_content(self):
        media_id = insert_media(self.conn, title="Some Forgettable Title")
        add_note(self.conn, media_id, "This has a fantastic twist involving a lighthouse keeper")

        results = search(self.conn, "lighthouse")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["media_id"], media_id)
        self.assertEqual(results[0]["matched_on"], "note")

    def test_search_prefix_matches_partial_words(self):
        insert_media(self.conn, title="Interstellar Journeys")
        results = search(self.conn, "Inter")
        self.assertEqual(len(results), 1)

    def test_empty_query_returns_no_results(self):
        insert_media(self.conn, title="Anything")
        self.assertEqual(search(self.conn, "   "), [])

    def test_search_excludes_hidden_media(self):
        media_id = insert_media(self.conn, title="Secret Home Video")
        self.conn.execute("UPDATE media SET hidden = 1 WHERE id = ?", (media_id,))
        self.conn.commit()

        self.assertEqual(search(self.conn, "Secret"), [])

    def test_search_limit_and_offset_page_results(self):
        for index in range(7):
            insert_media(self.conn, title=f"Boondocks Collection Vol {index}")

        first_page = search(self.conn, "Boondocks", limit=3, offset=0)
        second_page = search(self.conn, "Boondocks", limit=3, offset=3)
        self.assertEqual(len(first_page), 3)
        self.assertEqual(len(second_page), 3)
        first_ids = {row["media_id"] for row in first_page}
        second_ids = {row["media_id"] for row in second_page}
        self.assertEqual(first_ids & second_ids, set())

    def test_count_search_totals_matches_including_unpaged(self):
        for index in range(7):
            insert_media(self.conn, title=f"Boondocks Collection Vol {index}")
        insert_media(self.conn, title="Something Else Entirely")

        self.assertEqual(count_search(self.conn, "Boondocks"), 7)
        # A paged search shows fewer rows than the real total.
        self.assertLess(len(search(self.conn, "Boondocks", limit=3)), count_search(self.conn, "Boondocks"))

    def test_count_search_empty_query_is_zero(self):
        insert_media(self.conn, title="Anything")
        self.assertEqual(count_search(self.conn, "   "), 0)


if __name__ == "__main__":
    unittest.main()
