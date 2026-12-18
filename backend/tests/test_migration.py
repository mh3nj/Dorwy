import shutil
import tempfile
import unittest
from pathlib import Path

from dorwy.db import migrator
from dorwy.db.connection import connect, ensure_library
from dorwy.logs.service import list_logs
from dorwy.migration import service as migration
from dorwy.plugins.manifest import validate_manifest
from dorwy.portability.service import build_export_package
from dorwy.settings.service import set_setting
from tests.helpers import insert_media, temp_library


def _partially_migrated_library(through_version: int) -> tuple:
    """A database whose *schema* genuinely only has the first
    `through_version` migrations applied — not `ensure_library`'s
    always-fully-current database with the tracking table then rolled
    back by hand, which leaves the real schema already ahead of what
    `schema_migrations` claims and makes any further "pending"
    migration fail by trying to re-apply a change that's already
    there (e.g. `ALTER TABLE ... ADD COLUMN` erroring with "duplicate
    column name"). This copies only the first N real migration files
    into a scratch directory and applies genuinely just those.
    """
    tmp_dir = tempfile.TemporaryDirectory()
    db_path = Path(tmp_dir.name) / "library.db"
    subset_dir = Path(tmp_dir.name) / "migrations_subset"
    subset_dir.mkdir()
    for version, _description, path in migrator.discover_migrations():
        if version <= through_version:
            shutil.copy(path, subset_dir / path.name)

    conn = connect(db_path)
    migrator.apply_pending_migrations(conn, migrations_dir=subset_dir)
    return conn, db_path, tmp_dir


class VersionInfoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_get_version_info_shape(self):
        info = migration.get_version_info(self.conn)
        self.assertEqual(info["application_version"], migration.DORWY_VERSION)
        self.assertGreater(info["database_version"], 0)
        self.assertEqual(info["configuration_version"], "1")
        self.assertIn("1.0", info["plugin_sdk_versions_supported"])
        self.assertEqual(info["migration_count"], info["database_version"])

    def test_list_migration_history_matches_real_migrations_dir(self):
        history = migration.list_migration_history(self.conn)
        on_disk = migrator.discover_migrations()
        self.assertEqual(len(history), len(on_disk))
        self.assertEqual(history[0]["version"], 1)


class MigrationPreviewTests(unittest.TestCase):
    def test_up_to_date_database_reports_no_pending_migrations(self):
        conn, _, tmp = temp_library()
        try:
            preview = migration.preview_migration(conn)
            self.assertTrue(preview["up_to_date"])
            self.assertEqual(preview["pending_migrations"], [])
            self.assertFalse(preview["backup_recommended"])
        finally:
            conn.close()
            tmp.cleanup()

    def test_behind_database_reports_pending_migrations(self):
        conn, db_path, tmp = _partially_migrated_library(through_version=5)
        try:
            preview = migration.preview_migration(conn)
            self.assertFalse(preview["up_to_date"])
            self.assertTrue(preview["backup_recommended"])
            self.assertTrue(all(m["version"] > 5 for m in preview["pending_migrations"]))
        finally:
            conn.close()
            tmp.cleanup()


class RunMigrationWithBackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = _partially_migrated_library(through_version=3)
        self.backups_dir = Path(self._tmp.name) / "backups"

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_applies_pending_migrations_and_creates_backup(self):
        report = migration.run_migration_with_backup(self.conn, self.db_path, self.backups_dir)
        self.assertEqual(report["version_from"], 3)
        self.assertGreater(report["version_to"], 3)
        self.assertTrue(len(report["actions_performed"]) > 0)
        self.assertEqual(report["errors"], [])
        self.assertIsNotNone(report["backup_path"])
        self.assertTrue(Path(report["backup_path"]).is_file())

    def test_backup_can_be_skipped(self):
        report = migration.run_migration_with_backup(
            self.conn, self.db_path, self.backups_dir, create_backup_first=False
        )
        self.assertIsNone(report["backup_path"])

    def test_records_to_recovery_history(self):
        migration.run_migration_with_backup(self.conn, self.db_path, self.backups_dir)
        reports = migration.list_migration_reports(self.conn)
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]["outcome"], "success")
        self.assertEqual(reports[0]["result"]["version_from"], 3)

    def test_logs_the_migration(self):
        migration.run_migration_with_backup(self.conn, self.db_path, self.backups_dir)
        entries = list_logs(self.conn, component="migration")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["level"], "info")

    def test_already_current_database_still_produces_a_clean_report(self):
        migration.run_migration_with_backup(self.conn, self.db_path, self.backups_dir)
        second_report = migration.run_migration_with_backup(self.conn, self.db_path, self.backups_dir)
        self.assertEqual(second_report["actions_performed"], [])
        self.assertEqual(second_report["version_from"], second_report["version_to"])


class RollbackTests(unittest.TestCase):
    def test_explain_rollback_is_honest_about_not_supporting_it(self):
        result = migration.explain_rollback()
        self.assertFalse(result["rollback_supported"])
        self.assertEqual(result["recommended_action"], "restore_backup")
        self.assertTrue(len(result["reason"]) > 0)


class PluginCompatibilityTests(unittest.TestCase):
    def test_no_version_constraints_means_no_warnings(self):
        self.assertEqual(migration.check_plugin_compatibility({}), [])

    def test_minimum_version_above_current_warns(self):
        warnings = migration.check_plugin_compatibility({"min_dorwy_version": "99.0.0"})
        self.assertEqual(len(warnings), 1)
        self.assertIn("99.0.0", warnings[0])

    def test_maximum_version_below_current_warns(self):
        warnings = migration.check_plugin_compatibility({"max_dorwy_version": "0.0.1"})
        self.assertEqual(len(warnings), 1)

    def test_current_version_within_range_has_no_warnings(self):
        warnings = migration.check_plugin_compatibility(
            {"min_dorwy_version": "0.0.1", "max_dorwy_version": "99.0.0"}
        )
        self.assertEqual(warnings, [])

    def test_version_constraints_never_reach_manifest_validation_errors(self):
        # Part 17: LEGACY SUPPORT — unknown/optional fields must never
        # make an otherwise-valid manifest fail structural validation.
        manifest = {
            "id": "com.example.x", "name": "X", "version": "1.0.0", "sdk_version": "1.0",
            "min_dorwy_version": "0.0.1", "max_dorwy_version": "99.0.0",
        }
        self.assertEqual(validate_manifest(manifest), [])


class DeprecationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_empty_registry_means_nothing_flagged(self):
        self.assertEqual(migration.list_deprecated_settings_in_use(self.conn), [])

    def test_mechanism_flags_a_registered_deprecated_setting(self):
        original = dict(migration.DEPRECATED_SETTINGS)
        migration.DEPRECATED_SETTINGS["thumbnail_size"] = "Replaced by per-view display density in a future release."
        try:
            set_setting(self.conn, "thumbnail_size", "large")
            flagged = migration.list_deprecated_settings_in_use(self.conn)
            self.assertEqual(len(flagged), 1)
            self.assertEqual(flagged[0]["key"], "thumbnail_size")
        finally:
            migration.DEPRECATED_SETTINGS.clear()
            migration.DEPRECATED_SETTINGS.update(original)


class FutureMediaTypesTests(unittest.TestCase):
    def test_reports_distinct_media_types_in_use(self):
        conn, _, tmp = temp_library()
        try:
            insert_media(conn, title="A", media_type="movie")
            insert_media(conn, title="B", media_type="tv_show")
            insert_media(conn, title="C", media_type="movie")
            types = migration.list_known_media_types(conn)
            self.assertEqual(types, ["movie", "tv_show"])
        finally:
            conn.close()
            tmp.cleanup()

    def test_a_brand_new_media_type_needs_no_migration_to_appear(self):
        conn, _, tmp = temp_library()
        try:
            insert_media(conn, title="Something New", media_type="interactive_experience")
            self.assertIn("interactive_experience", migration.list_known_media_types(conn))
        finally:
            conn.close()
            tmp.cleanup()


class ExportFormatVersioningTests(unittest.TestCase):
    def test_export_package_includes_dorwy_and_schema_version(self):
        conn, _, tmp = temp_library()
        try:
            insert_media(conn, title="X")
            package = build_export_package(conn)
            self.assertEqual(package["dorwy_version"], migration.DORWY_VERSION)
            self.assertEqual(package["schema_version"], max(migrator.get_applied_versions(conn)))
        finally:
            conn.close()
            tmp.cleanup()

    def test_a_package_missing_the_newer_fields_still_imports(self):
        """Part 17: LEGACY SUPPORT — "gracefully handle... Older Export
        Files." A package built before `dorwy_version`/`schema_version`
        existed (simulated by deleting them) must still import fine."""
        from dorwy.portability.service import import_package

        source_conn, _, source_tmp = temp_library()
        insert_media(source_conn, title="Legacy Export")
        package = build_export_package(source_conn)
        del package["dorwy_version"]
        del package["schema_version"]

        import json

        pkg_dir = tempfile.TemporaryDirectory()
        package_path = Path(pkg_dir.name) / "legacy.json"
        package_path.write_text(json.dumps(package))

        target_conn, _, target_tmp = temp_library()
        try:
            summary = import_package(target_conn, "/nonexistent", package_path)
            self.assertEqual(summary["media_created"], 1)
        finally:
            source_conn.close()
            target_conn.close()
            source_tmp.cleanup()
            target_tmp.cleanup()
            pkg_dir.cleanup()


if __name__ == "__main__":
    unittest.main()
