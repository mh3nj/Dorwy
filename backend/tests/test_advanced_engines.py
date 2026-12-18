"""Unit tests for semantic search, watched-folder sync, NFO enrichment, and encrypted snapshots."""

import tempfile
import unittest
from pathlib import Path

from dorwy.db.connection import ensure_library
from dorwy.library import scanner, service as library_service, watcher
from dorwy.metadata import enrichment, service as metadata_service
from dorwy.portability import crypto
from dorwy.relationships import service as rel_service
from dorwy.search import semantic
from dorwy.tags import service as tags_service


def _insert(conn, title: str, media_type: str = "movie", description: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO media (media_type, title, sort_title, description) VALUES (?, ?, ?, ?)",
        (media_type, title, title.lower(), description),
    )
    conn.commit()
    return cur.lastrowid


class TestAdvancedEngines(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db_path = self.tmp / "library.db"
        self.conn = ensure_library(self.db_path)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_semantic_search_and_related_media(self):
        m1 = _insert(self.conn, "Blade Runner 2049", "movie", description="Rainy neon cyberpunk solitude")
        m2 = _insert(self.conn, "Ghost in the Shell", "anime", description="Cyberpunk future memory identity")
        m3 = _insert(self.conn, "Acoustic Morning", "music", description="Gentle acoustic guitar")

        tags_service.tag_media(self.conn, m1, "cyberpunk")
        tags_service.tag_media(self.conn, m2, "cyberpunk")
        rel_service.add_genre(self.conn, m1, "Sci-Fi")
        rel_service.add_genre(self.conn, m2, "Sci-Fi")

        # Mood/concept query matching via cluster + description
        hits = semantic.semantic_search(self.conn, "melancholic dystopia", limit=10)
        self.assertTrue(len(hits) >= 1)
        self.assertEqual(hits[0]["media_id"], m1)

        # Typo fuzzy trigram match
        fuzzy = semantic.semantic_search(self.conn, "Blad Runnr", limit=10)
        self.assertEqual(fuzzy[0]["media_id"], m1)

        # Related media should rank m2 highest for m1
        related = semantic.find_related_media(self.conn, m1, limit=5)
        self.assertTrue(len(related) >= 1)
        self.assertEqual(related[0]["media_id"], m2)
        self.assertNotEqual(related[0]["media_id"], m3)

    def test_watched_folder_sync_picks_up_new_files(self):
        media_dir = self.tmp / "movies"
        media_dir.mkdir()
        (media_dir / "First.Film.2020.mkv").write_bytes(b"v1")

        first = scanner.scan_folder(self.conn, media_dir, "movie")
        self.assertEqual(first.added, 1)

        cfg = watcher.set_watch_config(self.conn, True, interval_minutes=10)
        self.assertTrue(cfg["enabled"])
        self.assertEqual(cfg["interval_minutes"], 10)

        (media_dir / "Second.Film.2021.mkv").write_bytes(b"v2")
        report = watcher.sync_watched_folders(self.conn)
        self.assertEqual(report["synced_roots"], 1)
        self.assertEqual(report["total_added"], 1)
        self.assertEqual(library_service.count_media(self.conn, media_type="movie"), 2)

    def test_nfo_enrichment_respects_locked_fields(self):
        media_dir = self.tmp / "archive"
        media_dir.mkdir()
        video = media_dir / "Arrival.2016.mkv"
        video.write_bytes(b"video")
        nfo = media_dir / "Arrival.2016.nfo"
        nfo.write_text(
            """<movie>
                <title>Arrival (Extended)</title>
                <plot>A linguist decodes alien time perception.</plot>
                <premiered>2016-11-11</premiered>
                <runtime>116</runtime>
                <country>USA</country>
                <genre>Sci-Fi</genre>
                <tag>linguistics</tag>
                <director>Denis Villeneuve</director>
            </movie>""",
            encoding="utf-8",
        )

        scan = scanner.scan_folder(self.conn, media_dir, "movie")
        media_id = scan.added_media_ids[0]

        # User locks `title` before enrichment runs
        metadata_service.set_field_from_user(self.conn, media_id, "title", "Arrival — Director Cut")
        metadata_service.lock_field(self.conn, media_id, "title")

        report = enrichment.enrich_media_metadata(self.conn, media_id, source="local")
        self.assertIn("local_nfo", report["adapters_used"])
        self.assertIn("title", report["skipped_locked_fields"])
        self.assertIn("description", report["updated_fields"])
        self.assertIn("Sci-Fi", report["added_genres"])
        self.assertIn("linguistics", report["added_tags"])
        self.assertIn("Denis Villeneuve", report["added_people"])

        updated = library_service.get_media(self.conn, media_id)
        self.assertEqual(updated["title"], "Arrival — Director Cut")
        self.assertEqual(updated["runtime_seconds"], 116 * 60)

    def test_encrypted_snapshot_roundtrip_and_auth_check(self):
        mid = _insert(self.conn, "Secret Archive Item", "movie")
        enc_path = self.tmp / "vault.dorwyenc"

        exported = crypto.export_encrypted_snapshot(self.db_path, enc_path, "correct-horse-battery")
        self.assertTrue(enc_path.exists())
        self.assertEqual(exported["format"], "DORWY_ENC_V1")

        # Mutate live DB after snapshot
        library_service.trash_media(self.conn, mid)
        self.assertEqual(library_service.count_media(self.conn), 0)

        # Wrong passphrase must fail
        with self.assertRaises(ValueError):
            crypto.restore_encrypted_snapshot(self.db_path, enc_path, "wrong-passphrase")

        # Tampered file must fail
        tampered = self.tmp / "tampered.dorwyenc"
        raw_enc = bytearray(enc_path.read_bytes())
        raw_enc[-10] ^= 0xFF
        tampered.write_bytes(bytes(raw_enc))
        with self.assertRaises(ValueError):
            crypto.restore_encrypted_snapshot(self.db_path, tampered, "correct-horse-battery")

        # Valid restore brings the item back cleanly
        self.conn.close()
        crypto.restore_encrypted_snapshot(self.db_path, enc_path, "correct-horse-battery")
        self.conn = ensure_library(self.db_path)
        self.assertEqual(library_service.count_media(self.conn), 1)
        restored = library_service.get_media(self.conn, mid)
        self.assertEqual(restored["title"], "Secret Archive Item")


if __name__ == "__main__":
    unittest.main()
