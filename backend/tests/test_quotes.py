import unittest

from dorwy.quotes.service import (
    add_quote,
    edit_quote,
    get_quote_revisions,
    list_quotes,
    toggle_quote_favorite,
)
from tests.helpers import insert_media, temp_library


class QuotesServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_add_quote_stores_all_fields(self) -> None:
        quote = add_quote(
            self.conn,
            self.media_id,
            "There is no spoon.",
            timestamp_seconds=120,
            speaker="Spoon Boy",
            context="The waiting room",
            personal_thoughts="Blew my mind at 14.",
        )
        self.assertEqual(quote["quote_text"], "There is no spoon.")
        self.assertEqual(quote["speaker"], "Spoon Boy")
        self.assertEqual(quote["favorite"], 0)

    def test_quote_without_timestamp_is_allowed(self) -> None:
        quote = add_quote(self.conn, self.media_id, "A quote with no moment attached")
        self.assertIsNone(quote["timestamp_seconds"])

    def test_favorites_sort_first(self) -> None:
        first = add_quote(self.conn, self.media_id, "First", timestamp_seconds=10)
        second = add_quote(self.conn, self.media_id, "Second", timestamp_seconds=5)
        toggle_quote_favorite(self.conn, second["id"])

        ordered = list_quotes(self.conn, self.media_id)
        self.assertEqual(ordered[0]["id"], second["id"])
        self.assertEqual(ordered[1]["id"], first["id"])

    def test_edit_quote_archives_previous_text(self) -> None:
        quote = add_quote(self.conn, self.media_id, "Original wording")
        updated = edit_quote(self.conn, quote["id"], "Corrected wording")
        self.assertEqual(updated["quote_text"], "Corrected wording")

        revisions = get_quote_revisions(self.conn, quote["id"])
        self.assertEqual(len(revisions), 1)
        self.assertEqual(revisions[0]["quote_text"], "Original wording")

    def test_quote_feeds_the_timeline(self) -> None:
        add_quote(self.conn, self.media_id, "A memorable line", timestamp_seconds=42)
        event = self.conn.execute(
            "SELECT event_type, timestamp_seconds FROM timeline_events WHERE media_id = ?",
            (self.media_id,),
        ).fetchone()
        self.assertEqual(event["event_type"], "quote")
        self.assertEqual(event["timestamp_seconds"], 42)

    def test_favoriting_a_quote_notifies_but_unfavoriting_does_not(self) -> None:
        from dorwy.notifications.service import list_notifications

        quote = add_quote(self.conn, self.media_id, "A memorable line")
        toggle_quote_favorite(self.conn, quote["id"])  # favorite
        toggle_quote_favorite(self.conn, quote["id"])  # unfavorite

        favorite_notifications = [
            n for n in list_notifications(self.conn) if n["category"] == "favorite_quotes"
        ]
        self.assertEqual(len(favorite_notifications), 1)


if __name__ == "__main__":
    unittest.main()
