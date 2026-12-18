import unittest

from dorwy.command_palette.service import list_recent_items
from dorwy.settings.service import get_setting
from dorwy.workspaces.service import (
    create_workspace,
    delete_workspace,
    get_workspace,
    list_workspaces,
    rename_workspace,
    switch_workspace,
    update_workspace,
)
from tests.helpers import temp_library


class WorkspaceCrudTests(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_create_and_get(self):
        created = create_workspace(self.conn, "Reading", sidebar_collapsed="true", thumbnail_size="small")
        self.assertEqual(created["name"], "Reading")
        self.assertEqual(created["sidebar_collapsed"], "true")
        self.assertEqual(created["thumbnail_size"], "small")
        fetched = get_workspace(self.conn, created["id"])
        self.assertEqual(fetched, created)

    def test_empty_name_is_rejected(self):
        with self.assertRaises(ValueError):
            create_workspace(self.conn, "   ", sidebar_collapsed="false", thumbnail_size="medium")

    def test_duplicate_name_is_rejected(self):
        create_workspace(self.conn, "Focus", sidebar_collapsed="true", thumbnail_size="small")
        with self.assertRaises(Exception):
            create_workspace(self.conn, "Focus", sidebar_collapsed="false", thumbnail_size="large")

    def test_get_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            get_workspace(self.conn, 999)

    def test_list_is_alphabetical(self):
        create_workspace(self.conn, "Zebra", sidebar_collapsed="false", thumbnail_size="medium")
        create_workspace(self.conn, "Apple", sidebar_collapsed="false", thumbnail_size="medium")
        names = [w["name"] for w in list_workspaces(self.conn)]
        self.assertEqual(names, ["Apple", "Zebra"])

    def test_rename(self):
        created = create_workspace(self.conn, "Old Name", sidebar_collapsed="false", thumbnail_size="medium")
        renamed = rename_workspace(self.conn, created["id"], "New Name")
        self.assertEqual(renamed["name"], "New Name")

    def test_rename_to_empty_is_rejected(self):
        created = create_workspace(self.conn, "Keep", sidebar_collapsed="false", thumbnail_size="medium")
        with self.assertRaises(ValueError):
            rename_workspace(self.conn, created["id"], "")

    def test_update_overwrites_saved_layout(self):
        created = create_workspace(self.conn, "Layout", sidebar_collapsed="false", thumbnail_size="medium")
        updated = update_workspace(self.conn, created["id"], sidebar_collapsed="true")
        self.assertEqual(updated["sidebar_collapsed"], "true")
        self.assertEqual(updated["thumbnail_size"], "medium")  # untouched field stays put

    def test_delete(self):
        created = create_workspace(self.conn, "Temporary", sidebar_collapsed="false", thumbnail_size="medium")
        delete_workspace(self.conn, created["id"])
        self.assertEqual(list_workspaces(self.conn), [])

    def test_delete_missing_workspace_is_a_no_op(self):
        delete_workspace(self.conn, 999)  # must not raise


class WorkspaceSwitchTests(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_switch_applies_settings(self):
        created = create_workspace(self.conn, "Cozy", sidebar_collapsed="true", thumbnail_size="large")
        switch_workspace(self.conn, created["id"])
        self.assertEqual(get_setting(self.conn, "sidebar_collapsed"), "true")
        self.assertEqual(get_setting(self.conn, "thumbnail_size"), "large")

    def test_switch_records_a_recent_item(self):
        created = create_workspace(self.conn, "Cozy", sidebar_collapsed="true", thumbnail_size="large")
        switch_workspace(self.conn, created["id"])
        recent = list_recent_items(self.conn, "workspace")
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["item_label"], "Cozy")

    def test_switching_twice_moves_it_back_to_the_top_not_duplicated(self):
        created = create_workspace(self.conn, "Cozy", sidebar_collapsed="true", thumbnail_size="large")
        switch_workspace(self.conn, created["id"])
        switch_workspace(self.conn, created["id"])
        recent = list_recent_items(self.conn, "workspace")
        self.assertEqual(len(recent), 1)


if __name__ == "__main__":
    unittest.main()
