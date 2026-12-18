"""Import-time artwork pickup: sidecar images and embedded audio covers.

The scanner used to register files and nothing else — every imported
item had no poster, and music covers embedded in the files themselves
were invisible. These tests pin the new behavior: poster.jpg-style
sidecars become artwork, audio files with embedded cover art get an
album_cover extracted, and neither ever fails the import.
"""

import tempfile
import unittest
from pathlib import Path

from dorwy.library.scanner import scan_folder
from tests.helpers import temp_library

# A 1x1 transparent PNG — a real decodable image, tiny enough to inline.
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c626001000000ffff03000006000557bfabd40000000049454e44ae426082"
)

try:
    from mutagen.id3 import APIC, ID3, TIT2
    from mutagen.mp3 import MP3

    HAS_MUTAGEN = True
except ImportError:  # pragma: no cover
    HAS_MUTAGEN = False


# One MPEG-1 Layer III frame header (0xFFFB9000: 44.1 kHz, 128 kbps,
# no padding) followed by 413 bytes of non-zero payload — mutagen needs
# a valid second sync at the frame boundary, which all-zero bytes never
# provide. Four frames make a file mutagen accepts without complaint.
_MP3_FRAME = b"\xff\xfb\x90\x64" + bytes([0x55]) * 413
_MP3_BODY = _MP3_FRAME * 4


def make_mp3_with_cover(path: Path) -> None:
    """A minimal valid MP3 with an ID3v2 APIC (cover) frame."""
    tags = ID3()
    tags.add(TIT2(encoding=3, text="Cover Song"))
    tags.add(
        APIC(
            encoding=3,
            mime="image/png",
            type=3,  # front cover
            desc="",
            data=PNG_1PX,
        )
    )
    path.write_bytes(_MP3_BODY)
    tags.save(str(path))


@unittest.skipUnless(HAS_MUTAGEN, "mutagen not installed")
class TestEmbeddedCoverExtraction(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp_db = temp_library()
        self.assets_dir = Path(self.db_path).parent / "assets"
        self._tmp_media = tempfile.TemporaryDirectory()
        self.media_dir = Path(self._tmp_media.name)

    def tearDown(self):
        self.conn.close()
        self._tmp_db.cleanup()
        self._tmp_media.cleanup()

    def test_mp3_with_embedded_cover_gets_album_cover(self):
        make_mp3_with_cover(self.media_dir / "Cover Song.mp3")

        result = scan_folder(self.conn, self.media_dir, media_type="music", assets_dir=self.assets_dir)

        self.assertEqual(result.added, 1)
        self.assertEqual(result.artwork_count, 1)
        row = self.conn.execute(
            """
            SELECT ma.path, ma.source FROM media_artwork ma
            JOIN media m ON m.id = ma.media_id
            WHERE ma.artwork_type = 'album_cover'
            """
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["source"], "importer")
        self.assertTrue(Path(row["path"]).is_file())

    def test_mp3_without_cover_imports_cleanly_without_artwork(self):
        (self.media_dir / "Bare.mp3").write_bytes(b"\x00" * 64)

        result = scan_folder(self.conn, self.media_dir, media_type="music", assets_dir=self.assets_dir)

        self.assertEqual(result.added, 1)
        self.assertEqual(result.artwork_count, 0)
        count = self.conn.execute("SELECT COUNT(*) AS n FROM media_artwork").fetchone()["n"]
        self.assertEqual(count, 0)


class TestSidecarArtwork(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp_db = temp_library()
        self.assets_dir = Path(self.db_path).parent / "assets"
        self._tmp_media = tempfile.TemporaryDirectory()
        self.media_dir = Path(self._tmp_media.name)

    def tearDown(self):
        self.conn.close()
        self._tmp_db.cleanup()
        self._tmp_media.cleanup()

    def test_folder_poster_becomes_movie_poster(self):
        (self.media_dir / "Heat.1995.mkv").write_bytes(b"video")
        (self.media_dir / "poster.jpg").write_bytes(PNG_1PX)

        result = scan_folder(self.conn, self.media_dir, media_type="movie", assets_dir=self.assets_dir)

        self.assertEqual(result.added, 1)
        self.assertEqual(result.artwork_count, 1)
        row = self.conn.execute(
            "SELECT artwork_type, source FROM media_artwork WHERE media_id = ?", (result.added_media_ids[0],)
        ).fetchone()
        self.assertEqual(row["artwork_type"], "poster")
        self.assertEqual(row["source"], "importer")

    def test_same_stem_image_wins_for_audio(self):
        """"Track A.jpg" matches its same-named MP3 exactly, and the
        one image still decorates the other track (an album folder with
        a single cover.jpg gives every track that cover)."""
        (self.media_dir / "Track A.mp3").write_bytes(b"\x00" * 64)
        (self.media_dir / "Track B.mp3").write_bytes(b"\x00" * 64)
        (self.media_dir / "Track A.jpg").write_bytes(PNG_1PX)

        result = scan_folder(self.conn, self.media_dir, media_type="music", assets_dir=self.assets_dir)

        self.assertEqual(result.added, 2)
        self.assertEqual(result.artwork_count, 2)
        rows = self.conn.execute(
            """
            SELECT m.title, ma.path FROM media_artwork ma
            JOIN media m ON m.id = ma.media_id
            ORDER BY m.title
            """
        ).fetchall()
        self.assertEqual([row["title"] for row in rows], ["Track A", "Track B"])
        # Both tracks get their own copy of the same source image.

    def test_no_assets_dir_means_no_artwork_but_import_succeeds(self):
        (self.media_dir / "poster.jpg").write_bytes(PNG_1PX)
        (self.media_dir / "Solo.mkv").write_bytes(b"video")

        result = scan_folder(self.conn, self.media_dir, media_type="movie")

        self.assertEqual(result.added, 1)
        self.assertEqual(result.artwork_count, 0)


if __name__ == "__main__":
    unittest.main()
