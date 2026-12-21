import hashlib
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZIP_STORED, ZipFile

from reflowbench.epub import read_epub, score_structure
from reflowbench.fixtures import _FONT_FILES, _FONT_ROOT, generate


@unittest.skipUnless(
    importlib.util.find_spec("typst") and all((_FONT_ROOT / name).is_file() for name in _FONT_FILES),
    "fixture generation requires Typst and the fixture font packages",
)
class FixtureTests(unittest.TestCase):
    def test_generation_and_controls(self):
        with TemporaryDirectory() as directory:
            out = Path(directory) / "first"
            repeat = Path(directory) / "second"
            rows = [json.loads(line) for line in generate(out).read_text(encoding="utf-8").splitlines()]
            generate(repeat)
            self.assertEqual(len(rows), 13)
            for path in out.rglob("*"):
                if path.is_file():
                    self.assertEqual(path.read_bytes(), (repeat / path.relative_to(out)).read_bytes())

            tested_probes = {
                "force-equation": "expressions_matched",
                "station-table": "tables_matched",
                "two-column": "passages_ordered",
                "heading-structure": "headings_matched",
                "raised-units": "superscripts_ordered",
                "nested-bay-table": "nested_tables_ordered",
                "nested-spanned-table": "nested_tables_ordered",
                "inline-matrix-transpose": "math_superscripts_ordered",
            }
            for row in rows:
                identifier = row["id"]
                with self.subTest(identifier=identifier):
                    pdf = (out / row["source"]).read_bytes()
                    self.assertTrue(pdf.startswith(b"%PDF-"))
                    self.assertIn(b"/ToUnicode", pdf)
                    self.assertEqual(hashlib.sha256(pdf).hexdigest(), row["sha256"])

                    reference = (out / row["reference"]).read_text(encoding="utf-8")
                    good_path = out / "reference-epubs" / f"{identifier}.epub"
                    with ZipFile(good_path) as archive:
                        entry = archive.infolist()[0]
                        self.assertEqual(entry.filename, "mimetype")
                        self.assertEqual(entry.compress_type, ZIP_STORED)
                        self.assertEqual(archive.read(entry), b"application/epub+zip")
                        self.assertIsNone(archive.testzip())
                    good = read_epub(good_path)
                    bad = read_epub(out / "mutated-epubs" / f"{identifier}.epub")
                    self.assertEqual(" ".join(good["text"].split()), " ".join(reference.split()))
                    self.assertEqual(good["counts"]["broken_nav"], 0)
                    self.assertEqual(bad["counts"]["broken_nav"], 0)
                    good_probes = score_structure(good, row["truth"])
                    bad_probes = score_structure(bad, row["truth"])
                    for key, count in good_probes.items():
                        if key.endswith(("_matched", "_ordered")):
                            self.assertEqual(count, good_probes[key.rsplit("_", 1)[0] + "_expected"])
                    if identifier in {
                        "heading-structure", "nested-bay-table", "nested-spanned-table",
                        "inline-matrix-transpose",
                    }:
                        self.assertEqual(good["text"], bad["text"])
                    else:
                        self.assertNotEqual(good["text"], bad["text"])
                        self.assertEqual(good["headings"], bad["headings"])
                    if identifier in tested_probes:
                        key = tested_probes[identifier]
                        self.assertLess(bad_probes[key], good_probes[key])
