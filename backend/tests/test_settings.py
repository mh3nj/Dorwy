import unittest

from dorwy.settings import service as settings
from tests.helpers import temp_library


class SettingsServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_get_setting_falls_back_to_default(self):
        self.assertEqual(settings.get_setting(self.conn, "theme"), "dorwy-light")

    def test_set_then_get_overrides_default(self):
        settings.set_setting(self.conn, "theme", "dorwy-dark")
        self.assertEqual(settings.get_setting(self.conn, "theme"), "dorwy-dark")

    def test_all_settings_merges_defaults_and_overrides(self):
        settings.set_setting(self.conn, "theme", "dorwy-dark")
        merged = settings.all_settings(self.conn)
        self.assertEqual(merged["theme"], "dorwy-dark")
        self.assertEqual(merged["language"], "en")

    def test_safe_mode_defaults_to_inactive(self):
        self.assertFalse(settings.is_safe_mode_active(self.conn))

    def test_enable_and_disable_safe_mode(self):
        settings.enable_safe_mode(self.conn)
        self.assertTrue(settings.is_safe_mode_active(self.conn))
        settings.disable_safe_mode(self.conn)
        self.assertFalse(settings.is_safe_mode_active(self.conn))

    def test_reset_configuration_clears_overrides(self):
        settings.set_setting(self.conn, "theme", "dorwy-dark")
        settings.set_setting(self.conn, "language", "fr")
        result = settings.reset_configuration(self.conn)
        self.assertEqual(result["settings_reset"], 2)
        self.assertEqual(settings.get_setting(self.conn, "theme"), "dorwy-light")
        self.assertEqual(settings.get_setting(self.conn, "language"), "en")

    def test_reset_configuration_also_turns_off_safe_mode(self):
        settings.enable_safe_mode(self.conn)
        settings.reset_configuration(self.conn)
        self.assertFalse(settings.is_safe_mode_active(self.conn))

    def test_reset_theme_only_touches_theme(self):
        settings.set_setting(self.conn, "theme", "dorwy-dark")
        settings.set_setting(self.conn, "language", "fr")
        settings.reset_theme(self.conn)
        self.assertEqual(settings.get_setting(self.conn, "theme"), "dorwy-light")
        self.assertEqual(settings.get_setting(self.conn, "language"), "fr")


if __name__ == "__main__":
    unittest.main()
