import unittest

from dorwy.db.migrator import apply_pending_migrations, get_applied_versions
from tests.helpers import temp_library


class TestMigrator(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_initial_migration_applied(self):
        self.assertIn(1, get_applied_versions(self.conn))

    def test_core_tables_exist(self):
        tables = {
            row["name"]
            for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
            ).fetchall()
        }
        expected = {
            "media",
            "media_files",
            "collections",
            "media_collections",
            "tags",
            "media_tags",
            "people",
            "media_people",
            "genres",
            "media_genres",
            "notes",
            "timeline_events",
            "bookmarks",
            "watch_history",
            "ratings",
            "attachments",
            "lyrics",
            "history",
            "settings",
            "themes",
            "franchises",
            "schema_migrations",
        }
        missing = expected - tables
        self.assertEqual(missing, set(), f"Missing tables: {missing}")

    def test_foreign_keys_enabled(self):
        row = self.conn.execute("PRAGMA foreign_keys").fetchone()
        self.assertEqual(row[0], 1)

    def test_rerunning_migrations_is_a_noop(self):
        newly_applied = apply_pending_migrations(self.conn)
        self.assertEqual(newly_applied, [])


if __name__ == "__main__":
    unittest.main()
