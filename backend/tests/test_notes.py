import unittest

from dorwy.notes.service import (
    MaxReplyDepthError,
    add_note,
    edit_note,
    get_note_revisions,
    list_notes,
    restore_note_revision,
    toggle_note_favorite,
    toggle_note_pinned,
)
from tests.helpers import insert_media, temp_library


class TestNotes(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_root_note_has_depth_zero(self):
        note = add_note(self.conn, self.media_id, "First thoughts")
        self.assertEqual(note["depth"], 0)
        self.assertIsNone(note["parent_note_id"])

    def test_three_levels_of_replies_are_allowed(self):
        root = add_note(self.conn, self.media_id, "Root")
        reply1 = add_note(self.conn, self.media_id, "Reply 1", parent_note_id=root["id"])
        reply2 = add_note(self.conn, self.media_id, "Reply 2", parent_note_id=reply1["id"])

        self.assertEqual(reply1["depth"], 1)
        self.assertEqual(reply2["depth"], 2)

    def test_fourth_level_reply_is_rejected(self):
        root = add_note(self.conn, self.media_id, "Root")
        reply1 = add_note(self.conn, self.media_id, "Reply 1", parent_note_id=root["id"])
        reply2 = add_note(self.conn, self.media_id, "Reply 2", parent_note_id=reply1["id"])

        with self.assertRaises(MaxReplyDepthError):
            add_note(self.conn, self.media_id, "Reply 3", parent_note_id=reply2["id"])

    def test_list_notes_returns_all_notes_for_media(self):
        add_note(self.conn, self.media_id, "Note A")
        add_note(self.conn, self.media_id, "Note B")
        notes = list_notes(self.conn, self.media_id)
        self.assertEqual(len(notes), 2)

    def test_reply_must_belong_to_same_media(self):
        other_media_id = insert_media(self.conn, title="Other Movie")
        root = add_note(self.conn, self.media_id, "Root")
        with self.assertRaises(ValueError):
            add_note(self.conn, other_media_id, "Cross-media reply", parent_note_id=root["id"])

    def test_edit_note_updates_content_and_archives_previous(self):
        note = add_note(self.conn, self.media_id, "Original")
        updated = edit_note(self.conn, note["id"], "Revised")
        self.assertEqual(updated["markdown_content"], "Revised")

        revisions = get_note_revisions(self.conn, note["id"])
        self.assertEqual(len(revisions), 1)
        self.assertEqual(revisions[0]["markdown_content"], "Original")

    def test_multiple_edits_keep_full_history_in_order(self):
        note = add_note(self.conn, self.media_id, "v1")
        edit_note(self.conn, note["id"], "v2")
        edit_note(self.conn, note["id"], "v3")

        revisions = get_note_revisions(self.conn, note["id"])
        self.assertEqual([r["markdown_content"] for r in revisions], ["v1", "v2"])

    def test_restore_revision_brings_back_old_text_and_archives_current(self):
        note = add_note(self.conn, self.media_id, "v1")
        edit_note(self.conn, note["id"], "v2")
        first_revision_id = get_note_revisions(self.conn, note["id"])[0]["id"]

        restored = restore_note_revision(self.conn, note["id"], first_revision_id)
        self.assertEqual(restored["markdown_content"], "v1")

        # v2 (what was current before the restore) is now archived too.
        revisions = get_note_revisions(self.conn, note["id"])
        self.assertEqual([r["markdown_content"] for r in revisions], ["v1", "v2"])

    def test_toggle_pinned_and_favorite_are_independent(self):
        note = add_note(self.conn, self.media_id, "Note")
        pinned = toggle_note_pinned(self.conn, note["id"])
        self.assertEqual(pinned["pinned"], 1)
        self.assertEqual(pinned["favorite"], 0)

        favorited = toggle_note_favorite(self.conn, note["id"])
        self.assertEqual(favorited["pinned"], 1)
        self.assertEqual(favorited["favorite"], 1)

    def test_pinned_thread_sorts_first_but_keeps_replies_with_parent(self):
        first = add_note(self.conn, self.media_id, "First root")
        second = add_note(self.conn, self.media_id, "Second root")
        reply_to_second = add_note(self.conn, self.media_id, "Reply", parent_note_id=second["id"])

        toggle_note_pinned(self.conn, second["id"])

        ordered_ids = [note["id"] for note in list_notes(self.conn, self.media_id)]
        self.assertEqual(ordered_ids, [second["id"], reply_to_second["id"], first["id"]])

    def test_root_note_notifies_as_a_comment_reply_notifies_as_a_reply(self):
        from dorwy.notifications.service import list_notifications

        root = add_note(self.conn, self.media_id, "Root note")
        add_note(self.conn, self.media_id, "A reply", parent_note_id=root["id"])

        categories = [n["category"] for n in list_notifications(self.conn)]
        self.assertIn("comments", categories)
        self.assertIn("replies", categories)

    def test_pinning_notifies_but_unpinning_does_not(self):
        from dorwy.notifications.service import list_notifications

        note = add_note(self.conn, self.media_id, "Note")
        toggle_note_pinned(self.conn, note["id"])  # pin
        toggle_note_pinned(self.conn, note["id"])  # unpin

        pinned_notifications = [n for n in list_notifications(self.conn) if n["category"] == "pinned_notes"]
        self.assertEqual(len(pinned_notifications), 1)


if __name__ == "__main__":
    unittest.main()
