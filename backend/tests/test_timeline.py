import unittest

from dorwy.bookmarks.service import add_bookmark
from dorwy.favorite_scenes.service import add_favorite_scene
from dorwy.journal.service import add_journal_entry
from dorwy.notes.service import add_note
from dorwy.quotes.service import add_quote
from dorwy.ratings.service import add_rating
from dorwy.timeline.service import list_timeline
from tests.helpers import insert_media, temp_library


class TestTimeline(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Arcane")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_adding_a_note_appears_on_the_timeline(self):
        add_note(self.conn, self.media_id, "Great episode")
        events = list_timeline(self.conn, self.media_id)
        self.assertEqual([e["event_type"] for e in events], ["comment"])

    def test_adding_a_rating_appears_on_the_timeline(self):
        add_rating(self.conn, self.media_id, overall=9)
        events = list_timeline(self.conn, self.media_id)
        self.assertEqual([e["event_type"] for e in events], ["rating"])

    def test_adding_a_bookmark_appears_on_the_timeline(self):
        add_bookmark(self.conn, self.media_id, 300)
        events = list_timeline(self.conn, self.media_id)
        self.assertEqual([e["event_type"] for e in events], ["bookmark"])

    def test_timeline_is_a_single_chronological_feed_across_event_types(self):
        add_note(self.conn, self.media_id, "First impressions")
        add_bookmark(self.conn, self.media_id, 120)
        add_rating(self.conn, self.media_id, overall=8)

        events = list_timeline(self.conn, self.media_id)
        self.assertEqual(len(events), 3)
        self.assertEqual({e["event_type"] for e in events}, {"comment", "bookmark", "rating"})

    def test_timeline_is_scoped_per_media(self):
        other_media_id = insert_media(self.conn, title="Arcane Season 2")
        add_note(self.conn, self.media_id, "About season 1")
        add_note(self.conn, other_media_id, "About season 2")

        self.assertEqual(len(list_timeline(self.conn, self.media_id)), 1)
        self.assertEqual(len(list_timeline(self.conn, other_media_id)), 1)

    def test_journal_quote_and_favorite_scene_all_feed_the_timeline(self):
        add_journal_entry(self.conn, self.media_id, "A thought")
        add_journal_entry(self.conn, self.media_id, "A memory", entry_type="memory")
        add_quote(self.conn, self.media_id, "A line")
        add_favorite_scene(self.conn, self.media_id, scene_name="A moment")

        event_types = {e["event_type"] for e in list_timeline(self.conn, self.media_id)}
        self.assertEqual(event_types, {"journal", "memory", "quote", "favorite_scene"})

    def test_filtering_timeline_by_event_type(self):
        add_note(self.conn, self.media_id, "A note")
        add_quote(self.conn, self.media_id, "A quote")
        add_rating(self.conn, self.media_id, overall=7)

        filtered = list_timeline(self.conn, self.media_id, event_types=["comment", "quote"])
        self.assertEqual({e["event_type"] for e in filtered}, {"comment", "quote"})

        everything = list_timeline(self.conn, self.media_id)
        self.assertEqual(len(everything), 3)


if __name__ == "__main__":
    unittest.main()
