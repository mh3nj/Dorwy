"""Tests for imported-root management (list / preview / remove).

The user story this pins down: someone imported `D:\\Music` when they
meant `D:\\MusicVideos`, saw thousands of wrong items appear, and needs
to remove exactly that import — keep the files on disk, keep the rest
of the library untouched, and stay recoverable via Trash if the
address turns out to have been right after all.
"""

import unittest

from dorwy.collections.service import add_media_to_collection
from dorwy.library.roots import (
    list_imported_roots,
    preview_remove_imported_root,
    remove_imported_root,
)
from dorwy.library.scanner import scan_folder
from tests.helpers import temp_library


def _make_tree(base, files: dict[str, str]) -> str:
    for relative, content in files.items():
        path = base / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return str(base)


class TestImportedRoots(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        tmp_path = self._tmp.name
        self.good_dir = _make_tree(
            self._tmp_path(tmp_path, "good"),
            {"Album One/track1.mp3": "x", "Album One/track2.mp3": "x", "Album Two/track3.mp3": "x"},
        )
        self.wrong_dir = _make_tree(
            self._tmp_path(tmp_path, "wrong"),
            {"Wrong Album/trackW1.mp3": "x", "Wrong Album/trackW2.mp3": "x"},
        )
        # A sibling folder whose name *contains* the wrong folder's name —
        # removing "wrong" must never touch "wrong_extra".
        self.wrong_extra_dir = _make_tree(
            self._tmp_path(tmp_path, "wrong_extra"),
            {"Extra Album/trackE1.mp3": "x"},
        )

    def _tmp_path(self, base: str, name: str):
        from pathlib import Path

        return Path(base) / name

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def _import_all(self):
        scan_folder(self.conn, self.good_dir, media_type="music")
        scan_folder(self.conn, self.wrong_dir, media_type="music")
        scan_folder(self.conn, self.wrong_extra_dir, media_type="music")

    def test_list_reports_every_root_with_live_counts(self):
        self._import_all()

        roots = list_imported_roots(self.conn)
        by_root = {r["root_path"]: r for r in roots}

        self.assertEqual(len(roots), 3)
        self.assertEqual(by_root[self.good_dir]["media_count"], 3)
        self.assertEqual(by_root[self.wrong_dir]["media_count"], 2)
        self.assertTrue(all(r["exists_on_disk"] for r in roots))

    def test_preview_lists_exactly_what_removal_would_trash(self):
        self._import_all()

        preview = preview_remove_imported_root(self.conn, self.wrong_dir)
        self.assertEqual(preview["media_count"], 2)
        self.assertEqual({item["title"] for item in preview["items"]}, {"trackW1", "trackW2"})

        # Preview is a dry run: nothing was actually trashed.
        remaining = self.conn.execute(
            "SELECT COUNT(*) AS n FROM media WHERE trashed_at IS NULL"
        ).fetchone()["n"]
        self.assertEqual(remaining, 6)

    def test_remove_trashes_only_that_root_and_keeps_files(self):
        self._import_all()

        result = remove_imported_root(self.conn, self.wrong_dir)
        self.assertEqual(result["trashed_count"], 2)
        self.assertEqual(result["skipped_shared_count"], 0)

        active_titles = {
            row["title"]
            for row in self.conn.execute("SELECT title FROM media WHERE trashed_at IS NULL")
        }
        self.assertEqual(active_titles, {"track1", "track2", "track3", "trackE1"})

        trashed_titles = {
            row["title"] for row in self.conn.execute("SELECT title FROM media WHERE trashed_at IS NOT NULL")
        }
        self.assertEqual(trashed_titles, {"trackW1", "trackW2"})

        # Files on disk are never touched — restore from Trash brings
        # everything back, pointing at the same paths.
        for media_id in result["trashed_media_ids"]:
            path_row = self.conn.execute(
                "SELECT mf.absolute_path FROM media_files mf WHERE mf.media_id = ?",
                (media_id,),
            ).fetchone()
            self.assertTrue(path_row["absolute_path"].startswith(self.wrong_dir))

        # The removed root is pruned from the import log; the others stay.
        remaining_roots = {r["root_path"] for r in list_imported_roots(self.conn)}
        self.assertNotIn(self.wrong_dir, remaining_roots)
        self.assertIn(self.good_dir, remaining_roots)
        self.assertIn(self.wrong_extra_dir, remaining_roots)

    def test_remove_is_scoped_exactly_no_sibling_folder_bleed(self):
        """`wrong` and `wrong_extra` share a name prefix — removing one
        must leave the other completely alone."""
        self._import_all()

        remove_imported_root(self.conn, self.wrong_dir)

        extra_titles = {
            row["title"]
            for row in self.conn.execute("SELECT title FROM media WHERE trashed_at IS NULL")
        }
        self.assertIn("trackE1", extra_titles)

    def test_remove_keeps_media_that_also_lives_elsewhere(self):
        """A media item with a file both under the removed root and
        elsewhere survives — its other registration still points at a
        real file."""
        self._import_all()
        # Attach the good folder's track1 to a file under the wrong root too.
        self.conn.execute(
            "INSERT INTO media_files (media_id, absolute_path) VALUES (?, ?)",
            (1, str(self._tmp_path(self._tmp.name, "wrong/Wrong Album/track1.mp3"))),
        )
        self.conn.commit()

        result = remove_imported_root(self.conn, self.wrong_dir)
        self.assertEqual(result["skipped_shared_count"], 1)

        survivor = self.conn.execute(
            "SELECT trashed_at FROM media WHERE id = 1"
        ).fetchone()
        self.assertIsNone(survivor["trashed_at"])

    def test_removed_media_is_restorable_from_trash(self):
        self._import_all()
        result = remove_imported_root(self.conn, self.wrong_dir)

        from dorwy.library.service import restore_media

        for media_id in result["trashed_media_ids"]:
            restore_media(self.conn, media_id)

        active_titles = {
            row["title"]
            for row in self.conn.execute("SELECT title FROM media WHERE trashed_at IS NULL")
        }
        self.assertEqual(active_titles, {"track1", "track2", "track3", "trackW1", "trackW2", "trackE1"})

    def test_remove_records_history_and_never_touches_collections(self):
        self._import_all()
        # Put one wrong-folder item in a collection before removal.
        collection_row = self.conn.execute("SELECT id FROM collections LIMIT 1").fetchone()
        if collection_row is None:
            from dorwy.collections.service import create_collection

            collection_row = create_collection(self.conn, "Held")
        wrong_ids = [
            row["media_id"]
            for row in self.conn.execute(
                "SELECT mf.media_id AS media_id FROM media_files mf JOIN media m ON m.id = mf.media_id "
                "WHERE mf.absolute_path LIKE ? || '%' ORDER BY mf.media_id LIMIT 1",
                (self.wrong_dir,),
            )
        ]
        add_media_to_collection(self.conn, wrong_ids[0], collection_row["id"])

        result = remove_imported_root(self.conn, self.wrong_dir)

        actions = [
            row["action"]
            for row in self.conn.execute(
                "SELECT action FROM history WHERE media_id = ? ORDER BY id", (result["trashed_media_ids"][0],)
            )
        ]
        self.assertIn("trashed", actions)

        # The collection membership row still exists (soft delete keeps
        # references — restoring from Trash puts the item back in it).
        membership = self.conn.execute(
            "SELECT COUNT(*) AS n FROM media_collections WHERE media_id = ?", (wrong_ids[0],)
        ).fetchone()["n"]
        self.assertEqual(membership, 1)


if __name__ == "__main__":
    unittest.main()
