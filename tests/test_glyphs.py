import codecs
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.glyphs import LINES, generate
from reflowbench.registry import load_manifest


class GlyphChallengeTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.manifest = generate(self.root / "suite")
        self.rows = load_manifest(self.manifest)
        self.sources = {
            row["id"]: self.manifest.parent / row["source"] for row in self.rows
        }

    def test_manifest_and_generation_are_deterministic(self):
        self.assertEqual(len(self.rows), 4)
        self.assertEqual(len({row["sha256"] for row in self.rows}), 4)
        other = generate(self.root / "second")
        self.assertEqual(self.manifest.read_bytes(), other.read_bytes())
        for row in self.rows:
            for field in ("source", "reference"):
                relative = row[field]
                self.assertEqual(
                    (self.manifest.parent / relative).read_bytes(),
                    (other.parent / relative).read_bytes(),
                )

    def test_pdf_objects_encode_each_mechanism(self):
        documents = {identifier: path.read_bytes() for identifier, path in self.sources.items()}
        control = documents["glyph-control"]
        self.assertIn(b"/ToUnicode 6 0 R", control)
        self.assertIn(b"<48> <0048>", control)
        self.assertNotIn(b"/ToUnicode", documents["glyph-missing-map"])
        conflict = documents["glyph-conflicting-map"]
        self.assertIn(b"/ToUnicode 6 0 R", conflict)
        self.assertIn(b"<48> <0055>", conflict)
        duplicate = documents["glyph-duplicate-layer"]
        for line in LINES:
            operand = b"<" + line.encode("ascii").hex().encode("ascii") + b"> Tj"
            self.assertEqual(control.count(operand), 1)
            self.assertEqual(duplicate.count(operand), 2)
        self.assertEqual(duplicate.count(b"3 Tr"), len(LINES))

    def test_rendering_and_text_extraction_with_pymupdf(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("PyMuPDF is required for this integration test")

        expected = "\n".join(LINES) + "\n"
        extractions = {}
        rasters = set()
        for identifier, path in self.sources.items():
            with pymupdf.open(path) as pdf:
                self.assertEqual(len(pdf), 1)
                page = pdf[0]
                rasters.add(page.get_pixmap().samples)
                extractions[identifier] = page.get_text()
                if identifier == "glyph-duplicate-layer":
                    self.assertEqual(
                        [span["type"] for span in page.get_texttrace()],
                        [0, 0, 0, 3, 3, 3],
                    )
        self.assertEqual(len(rasters), 1)
        self.assertEqual(extractions["glyph-control"], expected)
        self.assertEqual(extractions["glyph-missing-map"], expected)
        self.assertEqual(extractions["glyph-conflicting-map"], codecs.encode(expected, "rot_13"))
        self.assertEqual(extractions["glyph-duplicate-layer"], expected * 2)
