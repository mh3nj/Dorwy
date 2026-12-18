import unittest

from dorwy.franchises.service import (
    create_franchise,
    list_franchises,
    list_media_by_franchise,
    set_media_franchise,
)
from tests.helpers import insert_media, temp_library


class TestFranchises(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="The Dark Knight")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_create_franchise(self):
        franchise = create_franchise(self.conn, "The Dark Knight Trilogy", description="Nolan's Batman films")
        self.assertEqual(franchise["name"], "The Dark Knight Trilogy")

    def test_assigning_a_media_item_to_a_franchise(self):
        franchise = create_franchise(self.conn, "The Dark Knight Trilogy")
        updated = set_media_franchise(self.conn, self.media_id, franchise["id"])
        self.assertEqual(updated["franchise_id"], franchise["id"])

    def test_list_media_by_franchise(self):
        franchise = create_franchise(self.conn, "The Dark Knight Trilogy")
        set_media_franchise(self.conn, self.media_id, franchise["id"])

        results = list_media_by_franchise(self.conn, franchise["id"])
        self.assertEqual([m["id"] for m in results], [self.media_id])

    def test_list_franchises_reports_item_count(self):
        franchise = create_franchise(self.conn, "The Dark Knight Trilogy")
        set_media_franchise(self.conn, self.media_id, franchise["id"])

        franchises = list_franchises(self.conn)
        self.assertEqual(franchises[0]["item_count"], 1)

    def test_clearing_a_franchise_assignment(self):
        franchise = create_franchise(self.conn, "The Dark Knight Trilogy")
        set_media_franchise(self.conn, self.media_id, franchise["id"])
        updated = set_media_franchise(self.conn, self.media_id, None)
        self.assertIsNone(updated["franchise_id"])


if __name__ == "__main__":
    unittest.main()
