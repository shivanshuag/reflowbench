import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import json

from reflowbench.compare import evaluate
from reflowbench.fixtures import _write_epub
from reflowbench.layouts import generate


@unittest.skipUnless(importlib.util.find_spec("typst"), "requires the fixtures extra")
class LayoutTests(unittest.TestCase):
    def test_layout_profiles_and_approved_orders(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            rows = [json.loads(line) for line in generate(root).read_text().splitlines()]
            self.assertEqual(len(rows), 3)
            for row in rows:
                identifier = row["id"]
                reference = (root / row["reference"]).read_text()
                truth = row["truth"]
                original = root / "reference-epubs" / f"{identifier}.epub"
                wrong = root / "mutated-epubs" / f"{identifier}.epub"
                good = evaluate(reference, original, truth, True, True, None, 0)
                bad = evaluate(reference, wrong, truth, True, True, None, 0)
                self.assertEqual(good["edits"], 0, identifier)
                self.assertGreater(bad["edits"], 0, identifier)
                if identifier == "wide-table":
                    self.assertEqual(good["cells_expected"], 13 * 9)
                    self.assertEqual(bad["cells_matched"], 12 * 9)
                elif identifier == "figure-gallery":
                    self.assertEqual(good["book_figures"], 8)
                    self.assertEqual(bad["captions_ordered"], 7)
                else:
                    self.assertEqual(good["passages_ordered"], 4)
                    self.assertEqual(bad["passages_ordered"], 3)
                    alternate = truth["alternate_reading_orders"][0]
                    title = truth["headings"][0]
                    reverse = root / "reverse.epub"
                    blocks = [("title", title), ("columns", alternate)]
                    _write_epub(reverse, (identifier, "layout", ["en"], ["Latn"], "ltr", [], blocks))
                    good = evaluate(reference, reverse, truth, True, True, None, 0)
                    self.assertEqual(good["edits"], 0)
                    self.assertEqual(good["passages_ordered"], 4)
                    invalid = {**truth, "alternate_reading_orders": [alternate[:-1]]}
                    with self.assertRaisesRegex(ValueError, "permute all"):
                        evaluate(reference, reverse, invalid, True, True, None, 0)
