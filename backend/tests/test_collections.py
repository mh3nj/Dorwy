import unittest

from dorwy.collections.service import (
    add_media_to_collection,
    count_collection_media,
    create_collection,
    list_collection_media,
    list_collections,
    list_collections_for_media,
    merge_collections,
    remove_media_from_collection,
)
from tests.helpers import insert_media, temp_library


class TestCollections(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Inception")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_create_collection_returns_the_new_row(self):
        collection = create_collection(self.conn, "Christopher Nolan", description="Mind-bending films")
        self.assertEqual(collection["name"], "Christopher Nolan")
        self.assertEqual(collection["description"], "Mind-bending films")

    def test_adding_media_never_touches_files_only_the_join_table(self):
        collection = create_collection(self.conn, "Favorites")
        add_media_to_collection(self.conn, self.media_id, collection["id"])

        media_in_collection = list_collection_media(self.conn, collection["id"])
        self.assertEqual([m["id"] for m in media_in_collection], [self.media_id])

    def test_media_may_belong_to_unlimited_collections(self):
        first = create_collection(self.conn, "Favorites")
        second = create_collection(self.conn, "Mind-blowing")
        add_media_to_collection(self.conn, self.media_id, first["id"])
        add_media_to_collection(self.conn, self.media_id, second["id"])

        collections = list_collections_for_media(self.conn, self.media_id)
        self.assertEqual({c["name"] for c in collections}, {"Favorites", "Mind-blowing"})

    def test_adding_same_media_twice_is_idempotent(self):
        collection = create_collection(self.conn, "Favorites")
        add_media_to_collection(self.conn, self.media_id, collection["id"])
        add_media_to_collection(self.conn, self.media_id, collection["id"])

        self.assertEqual(len(list_collection_media(self.conn, collection["id"])), 1)

    def test_removing_media_from_collection(self):
        collection = create_collection(self.conn, "Favorites")
        add_media_to_collection(self.conn, self.media_id, collection["id"])
        remove_media_from_collection(self.conn, self.media_id, collection["id"])

        self.assertEqual(list_collection_media(self.conn, collection["id"]), [])

    def test_count_collection_media_counts_and_respects_hidden(self):
        collection = create_collection(self.conn, "Count Me")
        first = insert_media(self.conn, title="First")
        second = insert_media(self.conn, title="Second")
        hidden = insert_media(self.conn, title="Hidden Item")
        add_media_to_collection(self.conn, first, collection["id"])
        add_media_to_collection(self.conn, second, collection["id"])
        add_media_to_collection(self.conn, hidden, collection["id"])
        self.conn.execute("UPDATE media SET hidden = 1 WHERE id = ?", (hidden,))
        self.conn.commit()

        self.assertEqual(count_collection_media(self.conn, collection["id"]), 2)

    def test_count_collection_media_empty_collection_is_zero(self):
        collection = create_collection(self.conn, "Empty")
        self.assertEqual(count_collection_media(self.conn, collection["id"]), 0)

    def test_list_collections_reports_item_count(self):
        collection = create_collection(self.conn, "Favorites")
        add_media_to_collection(self.conn, self.media_id, collection["id"])

        top_level = list_collections(self.conn)
        self.assertEqual(top_level[0]["item_count"], 1)

    def test_subcollections_are_scoped_to_their_parent(self):
        parent = create_collection(self.conn, "Franchises")
        child = create_collection(self.conn, "Dark Knight Trilogy", parent_collection_id=parent["id"])

        self.assertEqual([c["id"] for c in list_collections(self.conn)], [parent["id"]])
        self.assertEqual([c["id"] for c in list_collections(self.conn, parent["id"])], [child["id"]])


class TestMergeCollections(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_a = insert_media(self.conn, title="Movie A")
        self.media_b = insert_media(self.conn, title="Movie B")
        self.source = create_collection(self.conn, "Masterpeices")  # the typo is the point
        self.target = create_collection(self.conn, "Masterpieces")
        add_media_to_collection(self.conn, self.media_a, self.source["id"])
        add_media_to_collection(self.conn, self.media_b, self.target["id"])

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_merge_reassigns_media(self):
        merge_collections(self.conn, self.source["id"], self.target["id"])
        items = {row["id"] for row in list_collection_media(self.conn, self.target["id"])}
        self.assertEqual(items, {self.media_a, self.media_b})

    def test_merge_removes_the_source_collection(self):
        merge_collections(self.conn, self.source["id"], self.target["id"])
        names = {c["name"] for c in list_collections(self.conn)}
        self.assertNotIn("Masterpeices", names)

    def test_merge_reparents_subcollections(self):
        child = create_collection(self.conn, "Director's Cuts", parent_collection_id=self.source["id"])
        merge_collections(self.conn, self.source["id"], self.target["id"])
        subs = list_collections(self.conn, self.target["id"])
        self.assertEqual([c["id"] for c in subs], [child["id"]])

    def test_cannot_merge_a_collection_into_itself(self):
        with self.assertRaises(ValueError):
            merge_collections(self.conn, self.source["id"], self.source["id"])


if __name__ == "__main__":
    unittest.main()
