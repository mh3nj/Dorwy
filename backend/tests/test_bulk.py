import unittest

from dorwy.bulk.service import (
    bulk_add_tag,
    bulk_add_to_collection,
    bulk_create_snapshot,
    bulk_remove_tag,
    bulk_set_archived,
    bulk_set_favorite,
    bulk_set_pinned,
    bulk_verify_metadata,
)
from dorwy.collections.service import create_collection
from dorwy.library.service import get_media
from dorwy.tags.service import list_media_by_tag
from tests.helpers import insert_media, temp_library


class TestBulkActions(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_ids = [
            insert_media(self.conn, title="Movie A"),
            insert_media(self.conn, title="Movie B"),
            insert_media(self.conn, title="Movie C"),
        ]

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_bulk_add_tag_tags_every_item(self):
        result = bulk_add_tag(self.conn, self.media_ids, "Favorites Night")
        self.assertEqual(result["succeeded"], self.media_ids)
        self.assertEqual(result["failed"], [])
        tagged = {row["id"] for row in list_media_by_tag(self.conn, "Favorites Night")}
        self.assertEqual(tagged, set(self.media_ids))

    def test_bulk_remove_tag(self):
        bulk_add_tag(self.conn, self.media_ids, "Temp")
        bulk_remove_tag(self.conn, self.media_ids[:2], "Temp")
        tagged = {row["id"] for row in list_media_by_tag(self.conn, "Temp")}
        self.assertEqual(tagged, {self.media_ids[2]})

    def test_bulk_set_favorite(self):
        bulk_set_favorite(self.conn, self.media_ids, True)
        for media_id in self.media_ids:
            self.assertTrue(get_media(self.conn, media_id)["favorite"])

    def test_bulk_set_pinned_and_archived(self):
        bulk_set_pinned(self.conn, self.media_ids, True)
        bulk_set_archived(self.conn, self.media_ids[:1], True)
        self.assertTrue(get_media(self.conn, self.media_ids[0])["archived"])
        self.assertFalse(get_media(self.conn, self.media_ids[1])["archived"])

    def test_bulk_add_to_collection(self):
        collection = create_collection(self.conn, name="Movie Night")
        result = bulk_add_to_collection(self.conn, self.media_ids, collection["id"])
        self.assertEqual(result["succeeded"], self.media_ids)

    def test_a_bad_id_fails_without_aborting_the_rest(self):
        bad_id = 999999
        result = bulk_set_favorite(self.conn, [self.media_ids[0], bad_id, self.media_ids[1]], True)
        self.assertEqual(result["succeeded"], [self.media_ids[0], self.media_ids[1]])
        self.assertEqual(len(result["failed"]), 1)
        self.assertEqual(result["failed"][0]["media_id"], bad_id)
        self.assertIn("No such media item", result["failed"][0]["error"])
        # The good ids still went through despite the bad one in the batch.
        self.assertTrue(get_media(self.conn, self.media_ids[0])["favorite"])
        self.assertTrue(get_media(self.conn, self.media_ids[1])["favorite"])

    def test_bulk_create_snapshot(self):
        result = bulk_create_snapshot(self.conn, self.media_ids, label="Before the purge")
        self.assertEqual(result["succeeded"], self.media_ids)

    def test_bulk_verify_metadata_scopes_to_the_selection(self):
        report = bulk_verify_metadata(self.conn, self.media_ids)
        self.assertIn("checked", report)
        self.assertEqual(report["newly_missing_media_ids"], [])


if __name__ == "__main__":
    unittest.main()
