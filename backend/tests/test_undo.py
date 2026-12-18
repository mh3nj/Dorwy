import unittest

from dorwy.collections.service import add_media_to_collection, create_collection, list_collections_for_media
from dorwy.library.service import get_media, set_favorite
from dorwy.tags.service import list_tags_for_media, tag_media, untag_media
from dorwy.undo.service import get_undo_state, record_undoable_action, redo, undo
from tests.helpers import insert_media, temp_library


class TestUndoRedo(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Paprika")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_nothing_to_undo_on_a_fresh_library(self):
        state = get_undo_state(self.conn)
        self.assertFalse(state["can_undo"])
        self.assertFalse(state["can_redo"])
        result = undo(self.conn)
        self.assertFalse(result["undone"])

    def test_undo_reverses_a_favorite_toggle(self):
        set_favorite(self.conn, self.media_id, True)
        record_undoable_action(
            self.conn,
            "media_field_toggle",
            "Favorited 'Paprika'",
            {"media_id": self.media_id, "field": "favorite", "previous_value": False, "new_value": True},
        )
        self.assertTrue(get_media(self.conn, self.media_id)["favorite"])

        result = undo(self.conn)
        self.assertTrue(result["undone"])
        self.assertEqual(result["description"], "Favorited 'Paprika'")
        self.assertFalse(get_media(self.conn, self.media_id)["favorite"])

    def test_redo_reapplies_what_was_undone(self):
        set_favorite(self.conn, self.media_id, True)
        record_undoable_action(
            self.conn,
            "media_field_toggle",
            "Favorited 'Paprika'",
            {"media_id": self.media_id, "field": "favorite", "previous_value": False, "new_value": True},
        )
        undo(self.conn)
        self.assertFalse(get_media(self.conn, self.media_id)["favorite"])

        result = redo(self.conn)
        self.assertTrue(result["redone"])
        self.assertTrue(get_media(self.conn, self.media_id)["favorite"])

    def test_a_new_action_clears_the_redo_stack(self):
        set_favorite(self.conn, self.media_id, True)
        record_undoable_action(
            self.conn, "media_field_toggle", "Favorited 'Paprika'",
            {"media_id": self.media_id, "field": "favorite", "previous_value": False, "new_value": True},
        )
        undo(self.conn)
        self.assertTrue(get_undo_state(self.conn)["can_redo"])

        # A brand new undoable action happens...
        record_undoable_action(
            self.conn, "media_tag", "Tagged 'Paprika' with Anime",
            {"media_id": self.media_id, "tag_name": "Anime", "operation": "add"},
        )
        # ...and the old redo entry is gone, same as any conventional editor.
        self.assertFalse(get_undo_state(self.conn)["can_redo"])

    def test_undo_reverses_a_tag_addition(self):
        tag_media(self.conn, self.media_id, "Studio Madhouse")
        record_undoable_action(
            self.conn, "media_tag", "Tagged 'Paprika' with Studio Madhouse",
            {"media_id": self.media_id, "tag_name": "Studio Madhouse", "operation": "add"},
        )
        undo(self.conn)
        self.assertEqual(list_tags_for_media(self.conn, self.media_id), [])

    def test_undo_reverses_a_tag_removal(self):
        tag_media(self.conn, self.media_id, "Studio Madhouse")
        untag_media(self.conn, self.media_id, "Studio Madhouse")
        record_undoable_action(
            self.conn, "media_tag", "Removed tag Studio Madhouse",
            {"media_id": self.media_id, "tag_name": "Studio Madhouse", "operation": "remove"},
        )
        undo(self.conn)
        self.assertEqual([t["name"] for t in list_tags_for_media(self.conn, self.media_id)], ["Studio Madhouse"])

    def test_undo_reverses_a_collection_addition(self):
        collection = create_collection(self.conn, name="Satoshi Kon")
        add_media_to_collection(self.conn, self.media_id, collection["id"])
        record_undoable_action(
            self.conn, "media_collection", "Added Paprika to Satoshi Kon",
            {"media_id": self.media_id, "collection_id": collection["id"], "operation": "add"},
        )
        undo(self.conn)
        self.assertEqual(list_collections_for_media(self.conn, self.media_id), [])

    def test_undo_stack_is_last_in_first_out(self):
        set_favorite(self.conn, self.media_id, True)
        record_undoable_action(
            self.conn, "media_field_toggle", "Favorited 'Paprika'",
            {"media_id": self.media_id, "field": "favorite", "previous_value": False, "new_value": True},
        )
        tag_media(self.conn, self.media_id, "Anime")
        record_undoable_action(
            self.conn, "media_tag", "Tagged 'Paprika' with Anime",
            {"media_id": self.media_id, "tag_name": "Anime", "operation": "add"},
        )

        first_undo = undo(self.conn)
        self.assertEqual(first_undo["description"], "Tagged 'Paprika' with Anime")
        self.assertEqual(list_tags_for_media(self.conn, self.media_id), [])
        self.assertTrue(get_media(self.conn, self.media_id)["favorite"])  # not touched yet

        second_undo = undo(self.conn)
        self.assertEqual(second_undo["description"], "Favorited 'Paprika'")
        self.assertFalse(get_media(self.conn, self.media_id)["favorite"])

    def test_nothing_to_redo_after_a_fresh_undo_stack(self):
        result = redo(self.conn)
        self.assertFalse(result["redone"])


if __name__ == "__main__":
    unittest.main()
