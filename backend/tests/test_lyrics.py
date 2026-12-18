import unittest

from dorwy.lyrics.service import add_lyrics, get_latest_lyrics, list_lyrics
from tests.helpers import insert_media, temp_library


class TestLyrics(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Bohemian Rhapsody", media_type="music")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_add_plain_lyrics(self):
        lyrics = add_lyrics(self.conn, self.media_id, "Is this the real life...")
        self.assertEqual(lyrics["format"], "plain")

    def test_unknown_format_is_rejected(self):
        with self.assertRaises(ValueError):
            add_lyrics(self.conn, self.media_id, "...", format="karaoke")

    def test_get_latest_lyrics_returns_most_recent(self):
        add_lyrics(self.conn, self.media_id, "Draft one")
        latest = add_lyrics(self.conn, self.media_id, "Final version")
        result = get_latest_lyrics(self.conn, self.media_id)
        self.assertEqual(result["id"], latest["id"])

    def test_list_lyrics_keeps_every_version(self):
        add_lyrics(self.conn, self.media_id, "Draft one")
        add_lyrics(self.conn, self.media_id, "Final version")
        self.assertEqual(len(list_lyrics(self.conn, self.media_id)), 2)


if __name__ == "__main__":
    unittest.main()
