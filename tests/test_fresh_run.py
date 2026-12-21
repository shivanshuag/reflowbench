import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.fresh_run import run_engine, sha256
from scripts.local_tools import write_epub
from scripts.semantic_pilot import bind_output


class FreshRunTests(unittest.TestCase):
    def test_fresh_ledger_and_empty_epub_are_bound(self):
        def convert(command, pdf, epub, refusal, timeout, refusal_code):
            write_epub(epub, "", sha256(pdf), "pymupdf")
            return {"status": "emitted", "output_sha256": sha256(epub), "exit_code": 0}

        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "sample.pdf"
            source.write_bytes(b"synthetic")
            rows = [{"id": "sample", "source_sha256": {"pdf": sha256(source)}}]
            with patch("scripts.fresh_run._convert", side_effect=convert):
                engine, pins = run_engine("pymupdf", ["test"], root, root, rows)
            folder = root / engine
            pin = pins["sample"]["artifact"]
            epub, _ = bind_output(folder, "sample", pin)
            self.assertEqual(pin, {"status": "empty", "epub_sha256": sha256(epub)})
            entry = json.loads((folder / "run.jsonl").read_bytes())
            self.assertFalse(entry["reused"])
            self.assertEqual(entry["source_sha256"], sha256(source))
            self.assertEqual(entry["output_sha256"], pin["epub_sha256"])
            epub.write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "artifact pin differs"):
                bind_output(folder, "sample", pin)

    def test_mismatched_output_digest_stops_pinning(self):
        def convert(command, pdf, epub, refusal, timeout, refusal_code):
            write_epub(epub, "text", sha256(pdf), "pymupdf")
            return {"status": "emitted", "output_sha256": sha256(pdf), "exit_code": 0}

        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "sample.pdf"
            source.write_bytes(b"synthetic")
            rows = [{"id": "sample", "source_sha256": {"pdf": sha256(source)}}]
            with patch("scripts.fresh_run._convert", side_effect=convert):
                with self.assertRaisesRegex(ValueError, "EPUB SHA-256 differs"):
                    run_engine("pymupdf", ["test"], root, root, rows)
