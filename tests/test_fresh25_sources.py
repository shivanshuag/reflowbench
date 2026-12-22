from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pymupdf

from scripts.fresh25_sources import book_reference, fetch_pinned, transcript_reference
from scripts.reviewed_comparison import digest


class Fresh25SourcesTests(unittest.TestCase):
    def test_book_prose_witnesses_and_table_inventory(self):
        first = "The independently published paragraph wraps a word."
        repeated = "This paragraph appears twice in the publisher source."
        table = "This full sentence belongs to a table cell."
        last = "The final paragraph has a unique matching edition witness."
        publisher = (f"<html><body><p>{first}</p><p>{repeated}</p>"
                     f"<table><tr><td><p>{table}</p></td></tr></table>"
                     f"<p>{repeated}</p><p>{last}</p><p>Absent edition paragraph.</p></body></html>")
        pdf = "\n".join([first.replace("published", "pub-\nlished"), repeated, table, last])
        prose, math, evidence = book_reference(publisher.encode(), [pdf])
        self.assertEqual([node["text"] for node in prose], [first, last])
        self.assertEqual(math, [])
        self.assertEqual(evidence["source_tables"], 1)
        self.assertEqual(evidence["source_table_cells"], 1)

    def test_independent_transcript_excludes_page_turn(self):
        text = ("Opening text for this edition.\nArticle. I.\n"
                "Section. 1. Full first section.\nSection. 2. A fragment")
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), text)
            source = document.tobytes()
        prose, math, evidence = transcript_reference(
            source, ["OCR fragments"], {"article_heading": "Article. I.", "last_complete_section": 1},
        )
        self.assertEqual([node["id"] for node in prose], ["preamble", "section-1"])
        self.assertEqual(prose[1]["text"], "Section. 1. Full first section.")
        self.assertEqual(math, [])
        self.assertEqual(evidence["pdf_confirmed_passages"], 0)

    def test_fetch_rejects_changed_bytes_before_write(self):
        with TemporaryDirectory() as directory, patch("scripts.fresh25_sources.urlopen") as fetch:
            fetch.return_value.__enter__.return_value.read.return_value = b"changed bytes"
            path = Path(directory) / "source.pdf"
            with self.assertRaisesRegex(ValueError, "Upstream digest differs"):
                fetch_pinned("https://example.org/source.pdf", digest(b"original bytes"), path)
            self.assertFalse(path.exists())
