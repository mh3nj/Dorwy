import unittest

from dorwy.metadata.service import (
    FieldLockedError,
    get_field_history,
    get_field_states,
    lock_field,
    set_field,
    set_field_from_user,
    set_field_guess,
    unlock_field,
)
from tests.helpers import insert_media, temp_library


class MetadataServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Placeholder")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_unknown_field_rejected(self) -> None:
        with self.assertRaises(ValueError):
            set_field(self.conn, self.media_id, "not_a_real_field", "x", source="user", confidence="verified")

    def test_user_edit_marks_verified_and_owner_user(self) -> None:
        state = set_field_from_user(self.conn, self.media_id, "title", "The Matrix")
        self.assertEqual(state["confidence"], "verified")
        self.assertEqual(state["owner"], "user")

        row = self.conn.execute("SELECT title FROM media WHERE id = ?", (self.media_id,)).fetchone()
        self.assertEqual(row["title"], "The Matrix")

    def test_guess_marks_guessed_and_owner_importer(self) -> None:
        state = set_field_guess(self.conn, self.media_id, "title", "the.matrix")
        self.assertEqual(state["confidence"], "guessed")
        self.assertEqual(state["owner"], "importer")

    def test_missing_field_has_sensible_default_state(self) -> None:
        states = get_field_states(self.conn, self.media_id)
        self.assertEqual(states["description"]["confidence"], "missing")
        self.assertFalse(states["description"]["locked"])

    def test_locked_field_blocks_automatic_writes(self) -> None:
        set_field_from_user(self.conn, self.media_id, "title", "User Title")
        lock_field(self.conn, self.media_id, "title")

        with self.assertRaises(FieldLockedError):
            set_field(self.conn, self.media_id, "title", "Scraped Title", source="metadata_source", confidence="imported")

        row = self.conn.execute("SELECT title FROM media WHERE id = ?", (self.media_id,)).fetchone()
        self.assertEqual(row["title"], "User Title")

    def test_set_field_guess_skips_silently_when_locked(self) -> None:
        lock_field(self.conn, self.media_id, "title")
        result = set_field_guess(self.conn, self.media_id, "title", "Guessed Title")
        self.assertIsNone(result)

    def test_locked_field_still_editable_by_user(self) -> None:
        lock_field(self.conn, self.media_id, "title")
        state = set_field_from_user(self.conn, self.media_id, "title", "Still Mine")
        self.assertEqual(state["confidence"], "verified")

    def test_unlock_allows_automatic_writes_again(self) -> None:
        lock_field(self.conn, self.media_id, "title")
        unlock_field(self.conn, self.media_id, "title")
        state = set_field_guess(self.conn, self.media_id, "title", "Fresh Guess")
        self.assertEqual(state["confidence"], "guessed")

    def test_history_records_every_change(self) -> None:
        set_field_from_user(self.conn, self.media_id, "title", "First")
        set_field_from_user(self.conn, self.media_id, "title", "Second")

        history = get_field_history(self.conn, self.media_id, "title")
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["new_value"], "Second")
        self.assertEqual(history[0]["previous_value"], "First")
        self.assertEqual(history[1]["new_value"], "First")


if __name__ == "__main__":
    unittest.main()
