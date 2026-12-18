import tempfile
import unittest
from pathlib import Path

from dorwy.artwork.service import (
    add_artwork,
    add_gallery_image,
    generate_thumbnail,
    generate_thumbnails_batch,
    list_artwork,
    list_gallery,
    remove_artwork,
    remove_gallery_image,
    set_favorite_artwork,
    toggle_gallery_favorite,
)
from tests.helpers import insert_media, temp_library


def _make_fake_image(path: Path, size=(40, 30), color=(255, 0, 0)):
    from PIL import Image as PILImage

    img = PILImage.new("RGB", size, color)
    img.save(path)
    return path


class ArtworkServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Test Movie")

        self._work_dir = tempfile.TemporaryDirectory()
        self.work_dir = Path(self._work_dir.name)
        self.assets_dir = self.work_dir / "assets"
        self.cache_dir = self.work_dir / "cache"
        self.source_dir = self.work_dir / "sources"
        self.source_dir.mkdir()

        self.source_image = self.source_dir / "poster.png"
        _make_fake_image(self.source_image)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()
        self._work_dir.cleanup()

    def test_add_artwork_copies_file_and_sets_favorite(self) -> None:
        artwork = add_artwork(self.conn, self.assets_dir, self.media_id, "poster", self.source_image)
        self.assertTrue(Path(artwork["path"]).exists())
        self.assertNotEqual(Path(artwork["path"]), self.source_image)
        self.assertEqual(artwork["is_favorite"], 1)

        media_row = self.conn.execute(
            "SELECT poster_path FROM media WHERE id = ?", (self.media_id,)
        ).fetchone()
        self.assertEqual(media_row["poster_path"], artwork["path"])

    def test_original_file_untouched(self) -> None:
        add_artwork(self.conn, self.assets_dir, self.media_id, "poster", self.source_image)
        self.assertTrue(self.source_image.exists())

    def test_second_poster_becomes_favorite_and_updates_cached_column(self) -> None:
        first = add_artwork(self.conn, self.assets_dir, self.media_id, "poster", self.source_image)
        second_source = self.source_dir / "poster2.png"
        _make_fake_image(second_source, color=(0, 255, 0))
        second = add_artwork(self.conn, self.assets_dir, self.media_id, "poster", second_source)

        artworks = list_artwork(self.conn, self.media_id, "poster")
        self.assertEqual(len(artworks), 2)

        media_row = self.conn.execute(
            "SELECT poster_path FROM media WHERE id = ?", (self.media_id,)
        ).fetchone()
        self.assertEqual(media_row["poster_path"], second["path"])

        favorites = [a for a in artworks if a["is_favorite"]]
        self.assertEqual(len(favorites), 1)
        self.assertEqual(favorites[0]["id"], second["id"])

    def test_set_favorite_artwork_switches_active_image(self) -> None:
        first = add_artwork(self.conn, self.assets_dir, self.media_id, "poster", self.source_image)
        second_source = self.source_dir / "poster2.png"
        _make_fake_image(second_source)
        add_artwork(self.conn, self.assets_dir, self.media_id, "poster", second_source)

        set_favorite_artwork(self.conn, self.media_id, first["id"])
        media_row = self.conn.execute(
            "SELECT poster_path FROM media WHERE id = ?", (self.media_id,)
        ).fetchone()
        self.assertEqual(media_row["poster_path"], first["path"])

    def test_remove_favorite_promotes_remaining_artwork(self) -> None:
        first = add_artwork(self.conn, self.assets_dir, self.media_id, "poster", self.source_image)
        second_source = self.source_dir / "poster2.png"
        _make_fake_image(second_source)
        second = add_artwork(self.conn, self.assets_dir, self.media_id, "poster", second_source)

        remove_artwork(self.conn, second["id"])

        remaining = list_artwork(self.conn, self.media_id, "poster")
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["id"], first["id"])
        self.assertEqual(remaining[0]["is_favorite"], 1)

        media_row = self.conn.execute(
            "SELECT poster_path FROM media WHERE id = ?", (self.media_id,)
        ).fetchone()
        self.assertEqual(media_row["poster_path"], first["path"])

    def test_remove_only_artwork_clears_cached_column(self) -> None:
        artwork = add_artwork(self.conn, self.assets_dir, self.media_id, "poster", self.source_image)
        remove_artwork(self.conn, artwork["id"])

        media_row = self.conn.execute(
            "SELECT poster_path FROM media WHERE id = ?", (self.media_id,)
        ).fetchone()
        self.assertIsNone(media_row["poster_path"])
        self.assertFalse(Path(artwork["path"]).exists())

    def test_unknown_artwork_type_rejected(self) -> None:
        with self.assertRaises(ValueError):
            add_artwork(self.conn, self.assets_dir, self.media_id, "not_a_type", self.source_image)

    def test_gallery_add_list_remove(self) -> None:
        image1 = add_gallery_image(self.conn, self.assets_dir, self.media_id, self.source_image, caption="Scene 1")
        second_source = self.source_dir / "scene2.png"
        _make_fake_image(second_source)
        image2 = add_gallery_image(self.conn, self.assets_dir, self.media_id, second_source, caption="Scene 2")

        gallery = list_gallery(self.conn, self.media_id)
        self.assertEqual([g["id"] for g in gallery], [image1["id"], image2["id"]])
        self.assertEqual(gallery[0]["sort_order"], 0)
        self.assertEqual(gallery[1]["sort_order"], 1)

        remove_gallery_image(self.conn, image1["id"])
        remaining = list_gallery(self.conn, self.media_id)
        self.assertEqual(len(remaining), 1)
        self.assertFalse(Path(image1["path"]).exists())

    def test_generate_thumbnail_creates_smaller_cached_file(self) -> None:
        from PIL import Image as PILImage

        thumb_path = generate_thumbnail(self.cache_dir, self.source_image, max_size=10)
        self.assertTrue(Path(thumb_path).exists())
        with PILImage.open(thumb_path) as img:
            self.assertLessEqual(max(img.size), 10)

    def test_generate_thumbnail_is_cached_on_second_call(self) -> None:
        first = generate_thumbnail(self.cache_dir, self.source_image, max_size=50)
        mtime_first = Path(first).stat().st_mtime_ns

        second = generate_thumbnail(self.cache_dir, self.source_image, max_size=50)
        mtime_second = Path(second).stat().st_mtime_ns

        self.assertEqual(first, second)
        self.assertEqual(mtime_first, mtime_second)

    def test_thumbnail_digest_is_stable_across_fresh_processes(self) -> None:
        """The cache key must not depend on Python's per-process hash
        randomization (PYTHONHASHSEED). `cli.py` is invoked as a brand
        new subprocess for *every single* Tauri call (see
        `python_bridge.rs`), so a cache key that changed across processes
        would silently defeat the cache on every real call, even though
        a same-process test (like the one above) can't tell the
        difference — both calls in this file's process share one seed.
        """
        import subprocess
        import sys

        backend_root = Path(__file__).resolve().parents[1]
        snippet = (
            "from dorwy.artwork.service import generate_thumbnail; "
            f"print(generate_thumbnail({str(self.cache_dir)!r}, {str(self.source_image)!r}, max_size=50))"
        )
        outputs = set()
        for _ in range(2):
            result = subprocess.run(
                [sys.executable, "-c", snippet],
                cwd=backend_root,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs.add(result.stdout.strip())

        self.assertEqual(len(outputs), 1, f"thumbnail path changed across fresh processes: {outputs}")

    def test_generate_thumbnail_force_regenerates(self) -> None:
        first = generate_thumbnail(self.cache_dir, self.source_image, max_size=50)
        regenerated = generate_thumbnail(self.cache_dir, self.source_image, max_size=50, force=True)
        self.assertEqual(first, regenerated)  # same path, freshly re-rendered

    def test_batch_thumbnails_resolves_every_valid_source(self) -> None:
        second_image = self.source_dir / "backdrop.png"
        _make_fake_image(second_image, size=(60, 20))

        result = generate_thumbnails_batch(
            self.cache_dir, [str(self.source_image), str(second_image)], max_size=50
        )

        self.assertEqual(set(result.keys()), {str(self.source_image), str(second_image)})
        for thumb_path in result.values():
            self.assertTrue(Path(thumb_path).exists())

    def test_batch_thumbnails_skips_missing_files_without_failing(self) -> None:
        missing = str(self.source_dir / "does-not-exist.png")

        result = generate_thumbnails_batch(
            self.cache_dir, [str(self.source_image), missing], max_size=50
        )

        self.assertIn(str(self.source_image), result)
        self.assertNotIn(missing, result)

    def test_batch_thumbnails_reuses_single_file_cache(self) -> None:
        individually = generate_thumbnail(self.cache_dir, self.source_image, max_size=50)
        batch_result = generate_thumbnails_batch(self.cache_dir, [str(self.source_image)], max_size=50)

        self.assertEqual(batch_result[str(self.source_image)], individually)

    def test_gallery_image_with_timestamp_is_a_screenshot(self) -> None:
        screenshot = add_gallery_image(
            self.conn, self.assets_dir, self.media_id, self.source_image, caption="Nice frame", timestamp_seconds=930
        )
        self.assertEqual(screenshot["timestamp_seconds"], 930)
        self.assertEqual(screenshot["favorite"], 0)

    def test_toggle_gallery_favorite(self) -> None:
        image = add_gallery_image(self.conn, self.assets_dir, self.media_id, self.source_image)
        favorited = toggle_gallery_favorite(self.conn, image["id"])
        self.assertEqual(favorited["favorite"], 1)

        unfavorited = toggle_gallery_favorite(self.conn, image["id"])
        self.assertEqual(unfavorited["favorite"], 0)


if __name__ == "__main__":
    unittest.main()
