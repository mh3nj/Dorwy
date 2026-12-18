import unittest

from dorwy.command_palette.service import (
    add_command_alias,
    favorite_command,
    list_favorite_commands,
    list_frequent_commands,
    list_recent_commands,
    list_recent_items,
    record_command_execution,
    record_recent_item,
    remove_command_alias,
    resolve_command_alias,
    unfavorite_command,
)
from tests.helpers import temp_library


class TestCommandAliases(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_alias_resolves_to_its_command(self):
        add_command_alias(self.conn, "fav", "favorite_current_media")
        self.assertEqual(resolve_command_alias(self.conn, "fav"), "favorite_current_media")

    def test_unknown_alias_resolves_to_none(self):
        self.assertIsNone(resolve_command_alias(self.conn, "nope"))

    def test_alias_lookup_is_case_insensitive(self):
        add_command_alias(self.conn, "JR", "create_journal_entry")
        self.assertEqual(resolve_command_alias(self.conn, "jr"), "create_journal_entry")

    def test_redefining_an_alias_overwrites_it(self):
        add_command_alias(self.conn, "fav", "favorite_current_media")
        add_command_alias(self.conn, "fav", "open_favorites")
        self.assertEqual(resolve_command_alias(self.conn, "fav"), "open_favorites")

    def test_removing_an_alias(self):
        add_command_alias(self.conn, "fav", "favorite_current_media")
        remove_command_alias(self.conn, "fav")
        self.assertIsNone(resolve_command_alias(self.conn, "fav"))

    def test_empty_alias_is_rejected(self):
        with self.assertRaises(ValueError):
            add_command_alias(self.conn, "   ", "favorite_current_media")


class TestCommandFavorites(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_favoriting_a_command(self):
        favorite_command(self.conn, "open_settings")
        self.assertEqual(list_favorite_commands(self.conn), ["open_settings"])

    def test_favoriting_twice_does_not_duplicate(self):
        favorite_command(self.conn, "open_settings")
        favorite_command(self.conn, "open_settings")
        self.assertEqual(list_favorite_commands(self.conn), ["open_settings"])

    def test_unfavoriting_a_command(self):
        favorite_command(self.conn, "open_settings")
        unfavorite_command(self.conn, "open_settings")
        self.assertEqual(list_favorite_commands(self.conn), [])


class TestCommandUsage(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_recording_execution_creates_a_usage_row(self):
        record_command_execution(self.conn, "create_note")
        recent = list_recent_commands(self.conn)
        self.assertEqual(recent[0]["command_id"], "create_note")
        self.assertEqual(recent[0]["use_count"], 1)

    def test_repeated_execution_increments_the_count(self):
        for _ in range(3):
            record_command_execution(self.conn, "create_note")
        frequent = list_frequent_commands(self.conn)
        self.assertEqual(frequent[0]["use_count"], 3)

    def test_frequent_commands_are_ordered_by_use_count(self):
        for _ in range(5):
            record_command_execution(self.conn, "create_note")
        record_command_execution(self.conn, "open_settings")
        frequent = list_frequent_commands(self.conn)
        self.assertEqual([row["command_id"] for row in frequent], ["create_note", "open_settings"])

    def test_recent_commands_are_ordered_by_last_used(self):
        record_command_execution(self.conn, "open_settings")
        record_command_execution(self.conn, "create_note")
        recent = list_recent_commands(self.conn)
        self.assertEqual(recent[0]["command_id"], "create_note")


class TestRecentItems(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_recording_a_recent_item(self):
        record_recent_item(self.conn, "media", "42", "Blade Runner")
        recent = list_recent_items(self.conn, item_type="media")
        self.assertEqual(recent[0]["item_id"], "42")
        self.assertEqual(recent[0]["item_label"], "Blade Runner")

    def test_reaccessing_moves_item_to_the_top_without_duplicating(self):
        record_recent_item(self.conn, "media", "1", "First")
        record_recent_item(self.conn, "media", "2", "Second")
        record_recent_item(self.conn, "media", "1", "First")

        recent = list_recent_items(self.conn, item_type="media")
        self.assertEqual([row["item_id"] for row in recent], ["1", "2"])

    def test_recent_items_are_scoped_by_type(self):
        record_recent_item(self.conn, "media", "1", "A Movie")
        record_recent_item(self.conn, "search_query", "cyberpunk")

        media_only = list_recent_items(self.conn, item_type="media")
        self.assertEqual(len(media_only), 1)
        self.assertEqual(media_only[0]["item_type"], "media")

    def test_list_recent_items_without_type_returns_everything(self):
        record_recent_item(self.conn, "media", "1", "A Movie")
        record_recent_item(self.conn, "search_query", "cyberpunk")
        self.assertEqual(len(list_recent_items(self.conn)), 2)


if __name__ == "__main__":
    unittest.main()
