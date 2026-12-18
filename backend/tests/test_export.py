import tempfile
import unittest
from pathlib import Path

from dorwy.journal.service import add_journal_entry
from dorwy.notes.service import add_note
from dorwy.quotes.service import add_quote
from dorwy.export.service import export_media_knowledge, export_media_knowledge_to_file
from tests.helpers import insert_media, temp_library


class ExportServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="The Matrix")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_unknown_format_rejected(self) -> None:
        with self.assertRaises(ValueError):
            export_media_knowledge(self.conn, self.media_id, format="pdf")

    def test_export_includes_title(self) -> None:
        text = export_media_knowledge(self.conn, self.media_id, format="markdown")
        self.assertIn("The Matrix", text)

    def test_markdown_export_includes_all_sections(self) -> None:
        add_note(self.conn, self.media_id, "A note")
        add_journal_entry(self.conn, self.media_id, "A journal thought")
        add_journal_entry(self.conn, self.media_id, "A memory", entry_type="memory")
        add_quote(self.conn, self.media_id, "A quote", speaker="Neo")

        text = export_media_knowledge(self.conn, self.media_id, format="markdown")
        self.assertIn("## Journal", text)
        self.assertIn("A journal thought", text)
        self.assertIn("## Memories", text)
        self.assertIn("A memory", text)
        self.assertIn("## Quotes", text)
        self.assertIn("A quote", text)
        self.assertIn("Neo", text)
        self.assertIn("## Notes", text)
        self.assertIn("A note", text)

    def test_plain_text_export_has_no_markdown_syntax(self) -> None:
        add_quote(self.conn, self.media_id, "A quote")
        text = export_media_knowledge(self.conn, self.media_id, format="plain_text")
        self.assertNotIn("##", text)
        self.assertIn("QUOTES", text)

    def test_export_omits_empty_sections(self) -> None:
        text = export_media_knowledge(self.conn, self.media_id, format="markdown")
        self.assertNotIn("## Notes", text)
        self.assertNotIn("## Quotes", text)

    def test_export_to_file_writes_readable_file(self) -> None:
        add_note(self.conn, self.media_id, "A note to remember")
        with tempfile.TemporaryDirectory() as tmp_dir:
            target = Path(tmp_dir) / "export.md"
            written_path = export_media_knowledge_to_file(self.conn, self.media_id, target, format="markdown")
            self.assertEqual(written_path, str(target))
            content = target.read_text(encoding="utf-8")
            self.assertIn("A note to remember", content)

    def test_unknown_media_rejected(self) -> None:
        with self.assertRaises(ValueError):
            export_media_knowledge(self.conn, 9999, format="markdown")


if __name__ == "__main__":
    unittest.main()
