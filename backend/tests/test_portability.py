import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from dorwy.automation.service import create_rule
from dorwy.bookmarks.service import add_bookmark
from dorwy.collections.service import add_media_to_collection, create_collection
from dorwy.notes.service import add_note
from dorwy.portability import service as portability
from dorwy.quotes.service import add_quote
from dorwy.ratings.service import add_rating
from dorwy.tags.service import tag_media
from tests.helpers import insert_media, temp_library


class ExportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.assets_dir = Path(self._tmp.name) / "assets"
        self.media_id = insert_media(self.conn, title="Spirited Away", media_type="movie")
        add_note(self.conn, self.media_id, "First watch, loved it.")
        add_quote(self.conn, self.media_id, "No matter what happens, I'll love you.")
        tag_media(self.conn, self.media_id, "ghibli")
        add_rating(self.conn, self.media_id, overall=9.5)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_build_export_package_entire_library(self):
        package = portability.build_export_package(self.conn)
        self.assertEqual(package["dorwy_export_version"], portability.PACKAGE_FORMAT_VERSION)
        self.assertEqual(len(package["media"]), 1)
        item = package["media"][0]
        self.assertEqual(item["title"], "Spirited Away")
        self.assertEqual(len(item["notes"]), 1)
        self.assertEqual(len(item["quotes"]), 1)
        self.assertEqual(item["tags"], ["ghibli"])
        self.assertEqual(len(item["ratings"]), 1)
        self.assertIn("uuid", item)

    def test_build_export_package_narrows_by_include(self):
        package = portability.build_export_package(self.conn, include=["tags"])
        item = package["media"][0]
        self.assertIn("tags", item)
        self.assertNotIn("notes", item)
        self.assertNotIn("quotes", item)

    def test_unknown_sub_entity_type_rejected(self):
        with self.assertRaises(ValueError):
            portability.build_export_package(self.conn, include=["nonsense"])

    def test_export_to_json_file(self):
        destination = Path(self._tmp.name) / "export.json"
        result = portability.export_package_to_file(
            self.conn, self.assets_dir, destination, compressed=False
        )
        self.assertFalse(result["compressed"])
        loaded = json.loads(destination.read_text())
        self.assertEqual(len(loaded["media"]), 1)

    def test_export_to_zip_bundles_assets_under_assets_dir(self):
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        poster = self.assets_dir / "covers" / "poster.jpg"
        poster.parent.mkdir(parents=True, exist_ok=True)
        poster.write_bytes(b"fake-jpeg-bytes")
        self.conn.execute(
            "UPDATE media SET poster_path = ? WHERE id = ?", (str(poster), self.media_id)
        )
        self.conn.commit()

        destination = Path(self._tmp.name) / "export.zip"
        result = portability.export_package_to_file(self.conn, self.assets_dir, destination, compressed=True)
        self.assertEqual(result["asset_count"], 1)
        with zipfile.ZipFile(destination) as archive:
            names = archive.namelist()
            self.assertIn("manifest.json", names)
            self.assertIn("assets/covers/poster.jpg", names)

    def test_export_never_bundles_files_outside_assets_dir(self):
        # A source media file living elsewhere on disk (Part 2: only a
        # path is ever stored for those) must never end up copied in.
        outside_dir = Path(self._tmp.name) / "not_assets"
        outside_dir.mkdir()
        outside_file = outside_dir / "poster.jpg"
        outside_file.write_bytes(b"x")
        self.conn.execute(
            "UPDATE media SET poster_path = ? WHERE id = ?", (str(outside_file), self.media_id)
        )
        self.conn.commit()
        destination = Path(self._tmp.name) / "export2.zip"
        result = portability.export_package_to_file(self.conn, self.assets_dir, destination, compressed=True)
        self.assertEqual(result["asset_count"], 0)


class ArtworkRoundTripTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source_conn, _, self._source_tmp = temp_library()
        self.source_assets_dir = Path(self._source_tmp.name) / "assets"
        self.media_id = insert_media(self.source_conn, title="Akira", media_type="movie")
        poster = self.source_assets_dir / "covers" / "akira.jpg"
        poster.parent.mkdir(parents=True, exist_ok=True)
        poster.write_bytes(b"poster-bytes")
        self.source_conn.execute(
            "UPDATE media SET poster_path = ? WHERE id = ?", (str(poster), self.media_id)
        )
        self.source_conn.commit()

        self._pkg_dir = tempfile.TemporaryDirectory()
        self.package_path = Path(self._pkg_dir.name) / "export.zip"
        portability.export_package_to_file(
            self.source_conn, self.source_assets_dir, self.package_path, compressed=True
        )

        self.target_conn, _, self._target_tmp = temp_library()
        self.target_assets_dir = Path(self._target_tmp.name) / "assets"

    def tearDown(self) -> None:
        self.source_conn.close()
        self.target_conn.close()
        self._source_tmp.cleanup()
        self._target_tmp.cleanup()
        self._pkg_dir.cleanup()

    def test_poster_file_is_extracted_and_new_media_points_at_it(self):
        portability.import_package(self.target_conn, self.target_assets_dir, self.package_path, mode="merge")
        media = self.target_conn.execute("SELECT * FROM media WHERE title = 'Akira'").fetchone()
        self.assertIsNotNone(media["poster_path"])
        poster_path = Path(media["poster_path"])
        self.assertTrue(poster_path.is_file())
        self.assertEqual(poster_path.read_bytes(), b"poster-bytes")
        # And it must actually live under the *target* assets dir, not
        # a stale path copied verbatim from the source library.
        self.assertTrue(str(poster_path).startswith(str(self.target_assets_dir)))


class MaliciousPackageTests(unittest.TestCase):
    """A `.zip` package reaching `import_package` isn't necessarily one
    this build produced itself (Part 15: interoperating with packages
    from elsewhere) — these cover the "corrupted or adversarial file"
    end of that, not the normal export/import round trip."""

    def setUp(self) -> None:
        self.conn, _, self._tmp = temp_library()
        self.assets_dir = Path(self._tmp.name) / "assets"
        self._pkg_dir = tempfile.TemporaryDirectory()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()
        self._pkg_dir.cleanup()

    def _build_malicious_zip(self, evil_member_name: str) -> Path:
        package_path = Path(self._pkg_dir.name) / "evil.zip"
        manifest = {
            "dorwy_export_version": portability.PACKAGE_FORMAT_VERSION,
            "exported_at": "2026-01-01T00:00:00",
            "media": [
                {
                    "uuid": "not-a-real-uuid",
                    "title": "Decoy",
                    "media_type": "movie",
                    "poster_asset": "../../../../tmp/dorwy_zip_slip_pwned.txt",
                }
            ],
        }
        with zipfile.ZipFile(package_path, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr(evil_member_name, b"malicious payload")
        return package_path

    def test_path_traversal_member_is_rejected_not_written_outside_assets_dir(self):
        package_path = self._build_malicious_zip("assets/../../../../tmp/dorwy_zip_slip_pwned.txt")
        escape_target = Path("/tmp/dorwy_zip_slip_pwned.txt")
        escape_target.unlink(missing_ok=True)
        try:
            with self.assertRaises(ValueError):
                portability.import_package(self.conn, self.assets_dir, package_path, mode="merge")
            self.assertFalse(escape_target.exists())
        finally:
            escape_target.unlink(missing_ok=True)

    def test_absolute_path_member_is_rejected(self):
        package_path = self._build_malicious_zip("assets//etc/dorwy_zip_slip_pwned.txt")
        with self.assertRaises(ValueError):
            portability.import_package(self.conn, self.assets_dir, package_path, mode="merge")

    def test_well_behaved_member_still_extracts_normally(self):
        package_path = Path(self._pkg_dir.name) / "fine.zip"
        manifest = {
            "dorwy_export_version": portability.PACKAGE_FORMAT_VERSION,
            "exported_at": "2026-01-01T00:00:00",
            "media": [
                {"uuid": "fine-uuid", "title": "Well Behaved", "media_type": "movie", "poster_asset": "covers/ok.jpg"}
            ],
        }
        with zipfile.ZipFile(package_path, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("assets/covers/ok.jpg", b"fine bytes")
        portability.import_package(self.conn, self.assets_dir, package_path, mode="merge")
        extracted = self.assets_dir / "covers" / "ok.jpg"
        self.assertTrue(extracted.is_file())
        self.assertEqual(extracted.read_bytes(), b"fine bytes")

    def test_malicious_poster_asset_in_a_plain_json_package_is_not_recorded(self):
        # No zip at all here — a manifest with a hostile poster_asset
        # is a threat on its own, not only when bundled in a zip.
        package_path = Path(self._pkg_dir.name) / "evil.json"
        manifest = {
            "dorwy_export_version": portability.PACKAGE_FORMAT_VERSION,
            "exported_at": "2026-01-01T00:00:00",
            "media": [
                {
                    "uuid": "evil-json-uuid",
                    "title": "Sneaky",
                    "media_type": "movie",
                    "poster_asset": "../../../../etc/passwd",
                }
            ],
        }
        package_path.write_text(json.dumps(manifest), encoding="utf-8")
        portability.import_package(self.conn, self.assets_dir, package_path, mode="merge")
        media = self.conn.execute("SELECT * FROM media WHERE title = 'Sneaky'").fetchone()
        self.assertIsNotNone(media)
        self.assertIsNone(media["poster_path"])


class ZipHandleHygieneTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source_conn, _, self._source_tmp = temp_library()
        insert_media(self.source_conn, title="Handle Test", media_type="movie")
        self._pkg_dir = tempfile.TemporaryDirectory()
        self.package_path = Path(self._pkg_dir.name) / "export.zip"
        portability.export_package_to_file(
            self.source_conn, Path(self._source_tmp.name) / "assets", self.package_path, compressed=True
        )
        self.target_conn, _, self._target_tmp = temp_library()

    def tearDown(self) -> None:
        self.source_conn.close()
        self.target_conn.close()
        self._source_tmp.cleanup()
        self._target_tmp.cleanup()
        self._pkg_dir.cleanup()

    def test_preview_import_closes_its_zip_handle(self):
        from unittest.mock import patch

        # Patch close to *record* the call while still performing the
        # real close — patching it outright would leave the archive's
        # file handle genuinely open, which Windows forbids deleting
        # in tearDown (Linux tolerates it, Windows raises WinError 32).
        real_close = zipfile.ZipFile.close
        with patch.object(zipfile.ZipFile, "close", autospec=True, side_effect=real_close) as mock_close:
            portability.preview_import(self.target_conn, self.package_path, mode="merge")
            self.assertTrue(mock_close.called)


class ImportNewLibraryTests(unittest.TestCase):
    """Import into a library that has never seen this data before."""

    def setUp(self) -> None:
        self.source_conn, _, self._source_tmp = temp_library()
        self.media_id = insert_media(self.source_conn, title="Paprika", media_type="movie")
        add_note(self.source_conn, self.media_id, "A wild ride.")
        add_bookmark(self.source_conn, self.media_id, 120, name="Great scene")
        tag_media(self.source_conn, self.media_id, "anime")
        add_rating(self.source_conn, self.media_id, overall=8.0)
        collection = create_collection(self.source_conn, "Favorites")
        add_media_to_collection(self.source_conn, self.media_id, collection["id"])

        self.target_conn, _, self._target_tmp = temp_library()
        self.assets_dir = Path(self._target_tmp.name) / "assets"

        self._pkg_dir = tempfile.TemporaryDirectory()
        self.package_path = Path(self._pkg_dir.name) / "export.json"
        portability.export_package_to_file(self.source_conn, "/nonexistent", self.package_path, compressed=False)

    def tearDown(self) -> None:
        self.source_conn.close()
        self.target_conn.close()
        self._source_tmp.cleanup()
        self._target_tmp.cleanup()
        self._pkg_dir.cleanup()

    def test_preview_import_reports_all_new_without_writing(self):
        preview = portability.preview_import(self.target_conn, self.package_path, mode="merge")
        self.assertTrue(preview["dry_run"])
        self.assertEqual(preview["media_created"], 1)
        rows = self.target_conn.execute("SELECT COUNT(*) AS n FROM media").fetchone()
        self.assertEqual(rows["n"], 0)

    def test_import_creates_media_and_sub_entities(self):
        summary = portability.import_package(self.target_conn, self.assets_dir, self.package_path, mode="merge")
        self.assertFalse(summary["dry_run"])
        self.assertEqual(summary["media_created"], 1)
        media_row = self.target_conn.execute("SELECT * FROM media WHERE title = 'Paprika'").fetchone()
        self.assertIsNotNone(media_row)
        notes = self.target_conn.execute(
            "SELECT * FROM notes WHERE media_id = ?", (media_row["id"],)
        ).fetchall()
        self.assertEqual(len(notes), 1)
        tags = self.target_conn.execute(
            "SELECT tags.name FROM tags JOIN media_tags ON media_tags.tag_id = tags.id WHERE media_tags.media_id = ?",
            (media_row["id"],),
        ).fetchall()
        self.assertEqual([t["name"] for t in tags], ["anime"])

    def test_import_creates_matching_collection_membership(self):
        portability.import_package(self.target_conn, self.assets_dir, self.package_path, mode="merge")
        collection = self.target_conn.execute("SELECT * FROM collections WHERE name = 'Favorites'").fetchone()
        self.assertIsNotNone(collection)
        members = self.target_conn.execute(
            "SELECT media_id FROM media_collections WHERE collection_id = ?", (collection["id"],)
        ).fetchall()
        self.assertEqual(len(members), 1)

    def test_import_logs_a_run(self):
        portability.import_package(self.target_conn, self.assets_dir, self.package_path, mode="merge")
        runs = portability.list_import_runs(self.target_conn)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["mode"], "merge")
        self.assertEqual(runs[0]["summary"]["media_created"], 1)

    def test_dry_run_does_not_log_a_run(self):
        portability.import_package(self.target_conn, self.assets_dir, self.package_path, mode="merge", dry_run=True)
        self.assertEqual(portability.list_import_runs(self.target_conn), [])

    def test_rejects_unknown_mode(self):
        with self.assertRaises(ValueError):
            portability.import_package(self.target_conn, self.assets_dir, self.package_path, mode="nonsense")

    def test_rejects_incompatible_version(self):
        bad_path = Path(self._pkg_dir.name) / "bad.json"
        bad_path.write_text(json.dumps({"dorwy_export_version": "99.0", "media": []}))
        with self.assertRaises(ValueError):
            portability.import_package(self.target_conn, self.assets_dir, bad_path)


class ImportConflictModeTests(unittest.TestCase):
    """Import into a library that already has a matching media item."""

    def setUp(self) -> None:
        self.source_conn, _, self._source_tmp = temp_library()
        self.source_media_id = insert_media(self.source_conn, title="Perfect Blue", media_type="movie")
        add_note(self.source_conn, self.source_media_id, "Imported note.")
        self.source_conn.execute(
            "UPDATE media SET description = ? WHERE id = ?", ("A psychological thriller.", self.source_media_id)
        )
        self.source_conn.commit()

        self._pkg_dir = tempfile.TemporaryDirectory()
        self.package_path = Path(self._pkg_dir.name) / "export.json"
        portability.export_package_to_file(self.source_conn, "/nonexistent", self.package_path, compressed=False)

        self.target_conn, _, self._target_tmp = temp_library()
        self.assets_dir = Path(self._target_tmp.name) / "assets"
        # Same title/media_type, so identity matching finds it even
        # without a shared uuid (the two libraries are unrelated).
        self.target_media_id = insert_media(self.target_conn, title="Perfect Blue", media_type="movie")
        add_note(self.target_conn, self.target_media_id, "My own pre-existing note.")

    def tearDown(self) -> None:
        self.source_conn.close()
        self.target_conn.close()
        self._source_tmp.cleanup()
        self._target_tmp.cleanup()
        self._pkg_dir.cleanup()

    def test_skip_existing_does_not_touch_matched_media(self):
        summary = portability.import_package(
            self.target_conn, self.assets_dir, self.package_path, mode="skip_existing"
        )
        self.assertEqual(summary["media_created"], 0)
        self.assertEqual(summary["media_matched"], 1)
        notes = self.target_conn.execute(
            "SELECT * FROM notes WHERE media_id = ?", (self.target_media_id,)
        ).fetchall()
        self.assertEqual(len(notes), 1)  # only the pre-existing note

    def test_merge_fills_missing_fields_and_adds_new_notes_without_duplicating(self):
        summary = portability.import_package(self.target_conn, self.assets_dir, self.package_path, mode="merge")
        self.assertEqual(summary["media_matched"], 1)
        self.assertGreaterEqual(summary["media_fields_filled"], 1)
        media = self.target_conn.execute("SELECT * FROM media WHERE id = ?", (self.target_media_id,)).fetchone()
        self.assertEqual(media["description"], "A psychological thriller.")
        notes = self.target_conn.execute(
            "SELECT markdown_content FROM notes WHERE media_id = ?", (self.target_media_id,)
        ).fetchall()
        contents = {n["markdown_content"] for n in notes}
        self.assertEqual(contents, {"My own pre-existing note.", "Imported note."})

        # Re-importing the same package again must not duplicate the note.
        portability.import_package(self.target_conn, self.assets_dir, self.package_path, mode="merge")
        notes_again = self.target_conn.execute(
            "SELECT markdown_content FROM notes WHERE media_id = ?", (self.target_media_id,)
        ).fetchall()
        self.assertEqual(len(notes_again), 2)

    def test_merge_never_overwrites_a_field_that_already_has_a_value(self):
        self.target_conn.execute(
            "UPDATE media SET description = ? WHERE id = ?", ("My own description.", self.target_media_id)
        )
        self.target_conn.commit()
        portability.import_package(self.target_conn, self.assets_dir, self.package_path, mode="merge")
        media = self.target_conn.execute("SELECT * FROM media WHERE id = ?", (self.target_media_id,)).fetchone()
        self.assertEqual(media["description"], "My own description.")

    def test_replace_overwrites_matched_fields(self):
        self.target_conn.execute(
            "UPDATE media SET description = ? WHERE id = ?", ("Stale description.", self.target_media_id)
        )
        self.target_conn.commit()
        portability.import_package(self.target_conn, self.assets_dir, self.package_path, mode="replace")
        media = self.target_conn.execute("SELECT * FROM media WHERE id = ?", (self.target_media_id,)).fetchone()
        self.assertEqual(media["description"], "A psychological thriller.")


class PreviewMatchesImportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source_conn, _, self._source_tmp = temp_library()
        insert_media(self.source_conn, title="Millennium Actress", media_type="movie")
        self._pkg_dir = tempfile.TemporaryDirectory()
        self.package_path = Path(self._pkg_dir.name) / "export.json"
        portability.export_package_to_file(self.source_conn, "/nonexistent", self.package_path, compressed=False)
        self.target_conn, _, self._target_tmp = temp_library()
        self.assets_dir = Path(self._target_tmp.name) / "assets"

    def tearDown(self) -> None:
        self.source_conn.close()
        self.target_conn.close()
        self._source_tmp.cleanup()
        self._target_tmp.cleanup()
        self._pkg_dir.cleanup()

    def test_preview_then_real_import_agree_on_counts(self):
        preview = portability.preview_import(self.target_conn, self.package_path)
        summary = portability.import_package(self.target_conn, self.assets_dir, self.package_path)
        self.assertEqual(preview["media_created"], summary["media_created"])


class AutomationRuleRoundTripTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source_conn, _, self._source_tmp = temp_library()
        create_rule(
            self.source_conn, name="Tag masterpieces", trigger="rating_changed",
            actions=[{"type": "add_tag", "tag_name": "masterpiece"}],
        )
        self._pkg_dir = tempfile.TemporaryDirectory()
        self.package_path = Path(self._pkg_dir.name) / "export.json"
        portability.export_package_to_file(self.source_conn, "/nonexistent", self.package_path, compressed=False)
        self.target_conn, _, self._target_tmp = temp_library()
        self.assets_dir = Path(self._target_tmp.name) / "assets"

    def tearDown(self) -> None:
        self.source_conn.close()
        self.target_conn.close()
        self._source_tmp.cleanup()
        self._target_tmp.cleanup()
        self._pkg_dir.cleanup()

    def test_automation_rule_imported_disabled(self):
        summary = portability.import_package(self.target_conn, self.assets_dir, self.package_path)
        self.assertEqual(summary["automation_rules_imported"], 1)
        rule = self.target_conn.execute("SELECT * FROM automation_rules WHERE name = 'Tag masterpieces'").fetchone()
        self.assertIsNotNone(rule)
        self.assertEqual(rule["enabled"], 0)


class ArchiveModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.assets_dir = Path(self._tmp.name) / "assets"
        self.media_id = insert_media(self.conn, title="Whisper of the Heart", media_type="movie")
        add_note(self.conn, self.media_id, "Beautifully quiet film.")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_export_archive_writes_folder_and_index(self):
        destination = Path(self._tmp.name) / "archive"
        result = portability.export_archive(self.conn, self.assets_dir, destination)
        self.assertEqual(result["media_count"], 1)
        index = json.loads((destination / "index.json").read_text())
        self.assertEqual(len(index), 1)
        folder = destination / index[0]["folder"]
        self.assertTrue((folder / "knowledge.md").exists())
        content = (folder / "knowledge.md").read_text()
        self.assertIn("Whisper of the Heart", content)
        self.assertIn("Beautifully quiet film.", content)


if __name__ == "__main__":
    unittest.main()
