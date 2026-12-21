from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZIP_STORED, ZipFile

from reflowbench.epub import read_epub
from scripts.local_tools import extract, write_epub


class LocalToolsTests(TestCase):
    def test_local_epub_is_deterministic_and_preserves_text(self):
        with TemporaryDirectory() as folder:
            first, second = (Path(folder) / name for name in ("first.epub", "second.epub"))
            content = "a < b & c\f\x00日本語\n"
            for path in (first, second):
                write_epub(path, content, "a" * 64, "pdfminer")
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with ZipFile(first) as archive:
                mime = archive.infolist()[0]
                self.assertEqual(mime.filename, "mimetype")
                self.assertEqual(mime.compress_type, ZIP_STORED)
            self.assertEqual(read_epub(first)["text"].split(), ["a", "<", "b", "&", "c", "日本語"])

    def test_empty_extraction_is_readable(self):
        with TemporaryDirectory() as folder:
            output = Path(folder) / "empty.epub"
            write_epub(output, "", "a" * 64, "pdfminer")
            self.assertEqual(read_epub(output)["text"], "")

    def test_cam_pdf_preserves_valid_utf8_and_replaces_invalid_bytes(self):
        with patch.dict("os.environ", {"RB_CAM_PDF_SCRIPT": "/local/getpdftext"}):
            with patch("scripts.local_tools.subprocess.run") as command:
                command.return_value.stdout = b"ASCII " + "日本語".encode() + b"\xff tail"
                self.assertEqual(extract("cam-pdf", Path("/local/input.pdf")), "ASCII 日本語\ufffd tail")
