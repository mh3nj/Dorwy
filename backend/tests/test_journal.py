import unittest

from dorwy.journal.service import (
    add_journal_entry,
    edit_journal_entry,
    get_journal_entry_revisions,
    list_journal_entries,
    list_tags_for_journal_entry,
    tag_journal_entry,
)
from tests.helpers import insert_media, temp_library


class JournalServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_add_journal_entry_defaults_to_journal_type(self) -> None:
        entry = add_journal_entry(self.conn, self.media_id, "Watched this during university.")
        self.assertEqual(entry["entry_type"], "journal")
        self.assertIsNone(entry["title"])

    def test_add_memory_entry(self) -> None:
        entry = add_journal_entry(
            self.conn,
            self.media_id,
            "First movie I watched after graduation.",
            entry_type="memory",
        )
        self.assertEqual(entry["entry_type"], "memory")

    def test_unknown_entry_type_rejected(self) -> None:
        with self.assertRaises(ValueError):
            add_journal_entry(self.conn, self.media_id, "x", entry_type="diary")

    def test_list_journal_entries_filters_by_type(self) -> None:
        add_journal_entry(self.conn, self.media_id, "A journal entry", entry_type="journal")
        add_journal_entry(self.conn, self.media_id, "A memory", entry_type="memory")

        journal_only = list_journal_entries(self.conn, self.media_id, entry_type="journal")
        self.assertEqual(len(journal_only), 1)
        self.assertEqual(journal_only[0]["entry_type"], "journal")

        everything = list_journal_entries(self.conn, self.media_id)
        self.assertEqual(len(everything), 2)

    def test_mood_and_rating_snapshot_are_optional_and_stored(self) -> None:
        entry = add_journal_entry(
            self.conn,
            self.media_id,
            "Second watch changed my opinion.",
            mood="reflective",
            rating_snapshot=8.0,
        )
        self.assertEqual(entry["mood"], "reflective")
        self.assertEqual(entry["rating_snapshot"], 8.0)

    def test_edit_journal_entry_archives_previous_content(self) -> None:
        entry = add_journal_entry(self.conn, self.media_id, "Didn't enjoy it.")
        updated = edit_journal_entry(self.conn, entry["id"], "Second watch changed my opinion.")
        self.assertEqual(updated["content"], "Second watch changed my opinion.")

        revisions = get_journal_entry_revisions(self.conn, entry["id"])
        self.assertEqual(len(revisions), 1)
        self.assertEqual(revisions[0]["content"], "Didn't enjoy it.")

    def test_tagging_a_journal_entry(self) -> None:
        entry = add_journal_entry(self.conn, self.media_id, "content")
        tag_journal_entry(self.conn, entry["id"], "nostalgia")
        tag_journal_entry(self.conn, entry["id"], "comfort-watch")

        tags = list_tags_for_journal_entry(self.conn, entry["id"])
        self.assertEqual({t["name"] for t in tags}, {"nostalgia", "comfort-watch"})

    def test_journal_entry_feeds_the_timeline(self) -> None:
        add_journal_entry(self.conn, self.media_id, "content")
        event = self.conn.execute(
            "SELECT event_type FROM timeline_events WHERE media_id = ?", (self.media_id,)
        ).fetchone()
        self.assertEqual(event["event_type"], "journal")

    def test_journal_entry_notifies(self) -> None:
        from dorwy.notifications.service import list_notifications

        add_journal_entry(self.conn, self.media_id, "content")
        feed = list_notifications(self.conn)
        self.assertTrue(any(n["category"] == "journal_entries" for n in feed))


if __name__ == "__main__":
    unittest.main()
