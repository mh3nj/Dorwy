import unittest

from dorwy.shortcuts.service import (
    DEFAULT_SHORTCUTS,
    detect_shortcut_conflicts,
    export_shortcuts,
    get_shortcuts,
    import_shortcuts,
    reset_all_shortcuts,
    reset_shortcut,
    set_shortcut,
)
from tests.helpers import temp_library


class TestShortcuts(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_defaults_apply_with_no_overrides(self):
        effective = get_shortcuts(self.conn)
        self.assertEqual(effective["undo"], DEFAULT_SHORTCUTS["undo"])
        self.assertEqual(effective, DEFAULT_SHORTCUTS)

    def test_setting_a_shortcut_overrides_the_default(self):
        set_shortcut(self.conn, "undo", "Ctrl+Alt+Z")
        self.assertEqual(get_shortcuts(self.conn)["undo"], "Ctrl+Alt+Z")

    def test_setting_an_unknown_action_still_works(self):
        # A future action shouldn't need a migration to become bindable.
        set_shortcut(self.conn, "toggle_productivity_mode", "Ctrl+M")
        self.assertEqual(get_shortcuts(self.conn)["toggle_productivity_mode"], "Ctrl+M")

    def test_resetting_a_shortcut_reverts_to_default(self):
        set_shortcut(self.conn, "undo", "Ctrl+Alt+Z")
        reset_shortcut(self.conn, "undo")
        self.assertEqual(get_shortcuts(self.conn)["undo"], DEFAULT_SHORTCUTS["undo"])

    def test_reset_all_clears_every_override(self):
        set_shortcut(self.conn, "undo", "Ctrl+Alt+Z")
        set_shortcut(self.conn, "redo", "Ctrl+Alt+Y")
        reset_all_shortcuts(self.conn)
        self.assertEqual(get_shortcuts(self.conn), DEFAULT_SHORTCUTS)

    def test_empty_shortcut_is_rejected(self):
        with self.assertRaises(ValueError):
            set_shortcut(self.conn, "undo", "   ")

    def test_no_conflicts_by_default(self):
        self.assertEqual(detect_shortcut_conflicts(self.conn), [])

    def test_rebinding_two_actions_to_the_same_combo_is_a_conflict(self):
        set_shortcut(self.conn, "redo", DEFAULT_SHORTCUTS["undo"])
        conflicts = detect_shortcut_conflicts(self.conn)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["key_combo"], DEFAULT_SHORTCUTS["undo"])
        self.assertIn("redo", conflicts[0]["action_ids"])
        self.assertIn("undo", conflicts[0]["action_ids"])

    def test_export_only_includes_overrides_not_defaults(self):
        set_shortcut(self.conn, "undo", "Ctrl+Alt+Z")
        exported = export_shortcuts(self.conn)
        self.assertIn("Ctrl+Alt+Z", exported)
        self.assertNotIn(DEFAULT_SHORTCUTS["redo"], exported)

    def test_import_applies_a_profile(self):
        profile = export_shortcuts(self.conn)  # empty profile from a clean library
        set_shortcut(self.conn, "undo", "Ctrl+Alt+Z")
        profile = export_shortcuts(self.conn)

        reset_all_shortcuts(self.conn)
        self.assertEqual(get_shortcuts(self.conn)["undo"], DEFAULT_SHORTCUTS["undo"])

        import_shortcuts(self.conn, profile)
        self.assertEqual(get_shortcuts(self.conn)["undo"], "Ctrl+Alt+Z")

    def test_import_rejects_a_non_object_payload(self):
        with self.assertRaises(ValueError):
            import_shortcuts(self.conn, "[1, 2, 3]")


if __name__ == "__main__":
    unittest.main()
