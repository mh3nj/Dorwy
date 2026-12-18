import unittest

from dorwy.attachments.service import add_attachment, list_attachments, remove_attachment
from tests.helpers import insert_media, temp_library


class TestAttachments(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Dune")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_add_attachment_stores_path_and_type(self):
        attachment = add_attachment(
            self.conn, self.media_id, "/media/dune/poster-alt.jpg", "Alternate poster", "image"
        )
        self.assertEqual(attachment["attachment_type"], "image")
        self.assertEqual(attachment["path"], "/media/dune/poster-alt.jpg")

    def test_unknown_attachment_type_is_rejected(self):
        with self.assertRaises(ValueError):
            add_attachment(self.conn, self.media_id, "/tmp/x", "x", "not-a-real-type")

    def test_list_attachments_for_media(self):
        add_attachment(self.conn, self.media_id, "/tmp/a.jpg", "A", "image")
        add_attachment(self.conn, self.media_id, "/tmp/b.srt", "B", "subtitle")
        self.assertEqual(len(list_attachments(self.conn, self.media_id)), 2)

    def test_remove_attachment(self):
        attachment = add_attachment(self.conn, self.media_id, "/tmp/a.jpg", "A", "image")
        remove_attachment(self.conn, attachment["id"])
        self.assertEqual(list_attachments(self.conn, self.media_id), [])


if __name__ == "__main__":
    unittest.main()
