import tempfile
import unittest
from pathlib import Path

from dorwy.health import checks
from dorwy.library.service import set_completed
from dorwy.ratings.service import add_rating
from dorwy.tags.service import tag_media
from tests.helpers import insert_media, temp_library


class TestFileChecks(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self._dirs = tempfile.TemporaryDirectory()
        self.assets_dir = Path(self._dirs.name) / "assets"
        self.cache_dir = Path(self._dirs.name) / "cache"

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()
        self._dirs.cleanup()

    def test_missing_media_files_clean_by_default(self):
        result = checks.check_missing_media_files(self.conn)
        self.assertEqual(result["severity"], "ok")

    def test_missing_media_files_detects_flagged_rows(self):
        media_id = insert_media(self.conn)
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path, missing_since) VALUES (?, '/nope', datetime('now'))",
            (media_id,),
        )
        self.conn.commit()
        result = checks.check_missing_media_files(self.conn)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["repair_action"], "verify_media_files")

    def test_broken_artwork_detects_missing_poster_file(self):
        media_id = insert_media(self.conn)
        self.conn.execute("UPDATE media SET poster_path = 'covers/ghost.jpg' WHERE id = ?", (media_id,))
        self.conn.commit()
        result = checks.check_broken_artwork(self.conn, self.assets_dir)
        self.assertEqual(result["count"], 1)

    def test_broken_artwork_clean_when_file_exists(self):
        media_id = insert_media(self.conn)
        (self.assets_dir / "covers").mkdir(parents=True)
        (self.assets_dir / "covers" / "real.jpg").write_bytes(b"x")
        self.conn.execute("UPDATE media SET poster_path = 'covers/real.jpg' WHERE id = ?", (media_id,))
        self.conn.commit()
        result = checks.check_broken_artwork(self.conn, self.assets_dir)
        self.assertEqual(result["severity"], "ok")

    def test_missing_thumbnails_is_informational_not_a_defect(self):
        insert_media(self.conn)
        self.conn.execute("UPDATE media SET poster_path = 'covers/x.jpg' WHERE id = (SELECT id FROM media)")
        self.conn.commit()
        result = checks.check_missing_thumbnails(self.conn, self.cache_dir)
        self.assertEqual(result["severity"], "info")
        self.assertEqual(result["repair_action"], "generate_thumbnails_batch")


class TestDuplicateChecks(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_duplicate_tags_case_insensitive(self):
        self.conn.execute("INSERT INTO tags (name) VALUES ('Anime')")
        self.conn.execute("INSERT INTO tags (name) VALUES ('anime')")
        self.conn.commit()
        result = checks.check_duplicate_tags(self.conn)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["repair_action"], "merge_tags")

    def test_no_duplicate_tags(self):
        self.conn.execute("INSERT INTO tags (name) VALUES ('Anime')")
        self.conn.execute("INSERT INTO tags (name) VALUES ('Documentary')")
        self.conn.commit()
        result = checks.check_duplicate_tags(self.conn)
        self.assertEqual(result["severity"], "ok")

    def test_duplicate_collections(self):
        self.conn.execute("INSERT INTO collections (name) VALUES ('Favorites')")
        self.conn.execute("INSERT INTO collections (name) VALUES (' favorites ')")
        self.conn.commit()
        result = checks.check_duplicate_collections(self.conn)
        self.assertEqual(result["count"], 1)

    def test_duplicate_artists(self):
        self.conn.execute("INSERT INTO people (name) VALUES ('Yoko Kanno')")
        self.conn.commit()
        result = checks.check_duplicate_artists(self.conn)
        self.assertEqual(result["severity"], "ok")

    def test_duplicate_notes_on_same_media(self):
        media_id = insert_media(self.conn)
        self.conn.execute("INSERT INTO notes (media_id, markdown_content) VALUES (?, 'Great scene')", (media_id,))
        self.conn.execute("INSERT INTO notes (media_id, markdown_content) VALUES (?, 'Great scene')", (media_id,))
        self.conn.commit()
        result = checks.check_duplicate_notes(self.conn)
        self.assertEqual(result["count"], 1)

    def test_duplicate_media_uses_existing_detector(self):
        insert_media(self.conn, title="Paprika")
        insert_media(self.conn, title="Paprika")
        result = checks.check_duplicate_media(self.conn)
        self.assertEqual(result["count"], 2)


class TestValidityChecks(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_invalid_ratings_out_of_range(self):
        media_id = insert_media(self.conn)
        add_rating(self.conn, media_id, overall=15)
        result = checks.check_invalid_ratings(self.conn)
        self.assertEqual(result["severity"], "critical")
        self.assertEqual(result["count"], 1)

    def test_valid_ratings_are_clean(self):
        media_id = insert_media(self.conn)
        add_rating(self.conn, media_id, overall=8)
        result = checks.check_invalid_ratings(self.conn)
        self.assertEqual(result["severity"], "ok")

    def test_invalid_bookmarks_negative_timestamp(self):
        media_id = insert_media(self.conn)
        self.conn.execute("INSERT INTO bookmarks (media_id, timestamp_seconds) VALUES (?, -10)", (media_id,))
        self.conn.commit()
        result = checks.check_invalid_bookmarks(self.conn)
        self.assertEqual(result["count"], 1)

    def test_search_index_drift_detected(self):
        media_id = insert_media(self.conn)
        self.conn.execute("DELETE FROM search_index WHERE media_id = ?", (media_id,))
        self.conn.commit()
        result = checks.check_search_index_consistency(self.conn)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["repair_action"], "rebuild_search_index")

    def test_search_index_clean_after_normal_insert(self):
        insert_media(self.conn)
        result = checks.check_search_index_consistency(self.conn)
        self.assertEqual(result["severity"], "ok")


class TestOrphanChecks(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_orphaned_notes_clean_under_normal_fk_enforcement(self):
        media_id = insert_media(self.conn)
        self.conn.execute("INSERT INTO notes (media_id, markdown_content) VALUES (?, 'hi')", (media_id,))
        self.conn.commit()
        result = checks.check_orphaned_notes(self.conn)
        self.assertEqual(result["severity"], "ok")

    def test_orphaned_notes_detected_when_fk_bypassed(self):
        media_id = insert_media(self.conn)
        self.conn.execute("INSERT INTO notes (media_id, markdown_content) VALUES (?, 'hi')", (media_id,))
        self.conn.commit()
        # Simulate a manually-edited database bypassing FK cascade.
        self.conn.execute("PRAGMA foreign_keys = OFF")
        self.conn.execute("DELETE FROM media WHERE id = ?", (media_id,))
        self.conn.commit()
        self.conn.execute("PRAGMA foreign_keys = ON")
        result = checks.check_orphaned_notes(self.conn)
        self.assertEqual(result["count"], 1)


class TestAutomationAndThemeChecks(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_automation_rule_with_no_actions_is_flagged(self):
        self.conn.execute(
            "INSERT INTO automation_rules (name, trigger, conditions_json, actions_json) VALUES ('x', 'favorited', '[]', '[]')"
        )
        self.conn.commit()
        result = checks.check_automation_rules(self.conn)
        self.assertEqual(result["count"], 1)

    def test_automation_rule_referencing_missing_collection_is_flagged(self):
        import json

        self.conn.execute(
            "INSERT INTO automation_rules (name, trigger, conditions_json, actions_json) VALUES (?, ?, ?, ?)",
            ("x", "favorited", "[]", json.dumps([{"type": "add_collection", "collection_id": 999}])),
        )
        self.conn.commit()
        result = checks.check_automation_rules(self.conn)
        self.assertEqual(result["count"], 1)

    def test_valid_automation_rule_is_clean(self):
        import json

        self.conn.execute("INSERT INTO collections (name) VALUES ('Favorites')")
        collection_id = self.conn.execute("SELECT id FROM collections").fetchone()[0]
        self.conn.execute(
            "INSERT INTO automation_rules (name, trigger, conditions_json, actions_json) VALUES (?, ?, ?, ?)",
            ("x", "favorited", "[]", json.dumps([{"type": "add_collection", "collection_id": collection_id}])),
        )
        self.conn.commit()
        result = checks.check_automation_rules(self.conn)
        self.assertEqual(result["severity"], "ok")

    def test_theme_validation_flags_missing_colors_key(self):
        import json

        self.conn.execute(
            "INSERT INTO themes (name, definition_json) VALUES ('broken', ?)", (json.dumps({"fonts": {}}),)
        )
        self.conn.commit()
        result = checks.check_theme_validation(self.conn)
        self.assertEqual(result["count"], 1)

    def test_settings_validation_flags_bad_boolean(self):
        self.conn.execute("INSERT INTO settings (key, value) VALUES ('pause_heavy_jobs_on_battery', 'maybe')")
        self.conn.commit()
        result = checks.check_settings_validation(self.conn)
        self.assertEqual(result["count"], 1)

    def test_settings_validation_clean_for_valid_boolean(self):
        self.conn.execute("INSERT INTO settings (key, value) VALUES ('pause_heavy_jobs_on_battery', 'true')")
        self.conn.commit()
        result = checks.check_settings_validation(self.conn)
        self.assertEqual(result["severity"], "ok")


class TestDatabaseCacheBackupChecks(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self._dirs = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()
        self._dirs.cleanup()

    def test_database_integrity_clean_on_fresh_library(self):
        result = checks.check_database_integrity(self.conn)
        self.assertEqual(result["severity"], "ok")

    def test_cache_size_flags_when_over_guideline(self):
        cache_dir = Path(self._dirs.name) / "cache"
        cache_dir.mkdir()
        (cache_dir / "big.bin").write_bytes(b"0" * 1000)
        result = checks.check_cache_size(cache_dir, max_mb=0)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["repair_action"], "clear_cache")

    def test_backup_status_flags_no_backup(self):
        backups_dir = Path(self._dirs.name) / "backups"
        result = checks.check_backup_status(backups_dir)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["repair_action"], "create_backup")

    def test_backup_status_clean_with_recent_backup(self):
        from dorwy.jobs.resources import create_backup

        backups_dir = Path(self._dirs.name) / "backups"
        create_backup(self.db_path, backups_dir)
        result = checks.check_backup_status(backups_dir)
        self.assertEqual(result["severity"], "ok")

    def test_library_configuration_clean(self):
        result = checks.check_library_configuration(self.conn, self.db_path)
        self.assertEqual(result["severity"], "ok")

    def test_snapshot_consistency_clean(self):
        media_id = insert_media(self.conn)
        set_completed(self.conn, media_id, True)
        self.conn.execute(
            "INSERT INTO snapshots (media_id, snapshot_type, state_json) VALUES (?, 'manual', '{}')", (media_id,)
        )
        self.conn.commit()
        result = checks.check_snapshot_consistency(self.conn)
        self.assertEqual(result["severity"], "ok")


if __name__ == "__main__":
    unittest.main()
