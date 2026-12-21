import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from reflowbench.math_quality import compare


LEFT = "This independent relation uses"
RIGHT = "throughout the subsequent derivation."
SIMPLE = '<math xmlns="http://www.w3.org/1998/Math/MathML"><msup><mi>x</mi><mn>2</mn></msup></math>'
COMPLEX = '<math xmlns="http://www.w3.org/1998/Math/MathML"><msqrt><mi>x</mi></msqrt></math>'


class MathQualityTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def epub(self, name, formula):
        path = self.root / name
        with ZipFile(path, "w") as book:
            book.writestr("META-INF/container.xml", '<container><rootfile full-path="main.opf"/></container>')
            book.writestr("main.opf", '<package><manifest><item id="item" href="page.xhtml" '
                          'media-type="application/xhtml+xml"/></manifest>'
                          '<spine><itemref idref="item"/></spine></package>')
            book.writestr("page.xhtml", f"<html><body><p>{LEFT} {formula} {RIGHT}</p></body></html>")
        return path

    def setup_pair(self, baseline, candidate, math=SIMPLE):
        source = self.root / "source.xml"
        source.write_text(
            f'<article><body><p>{LEFT} <inline-formula id="first">{math}</inline-formula> {RIGHT}</p>'
            f'<table-wrap><p><inline-formula id="nested">{math}</inline-formula></p></table-wrap>'
            f'<disp-formula-group><disp-formula id="display">{math}</disp-formula></disp-formula-group>'
            f'</body></article>'
        )
        return source, self.epub("baseline.epub", baseline), self.epub("candidate.epub", candidate)

    def test_roles_structure_and_selectable_fidelity_are_independent(self):
        paths = self.setup_pair("x2", "x<sup>2</sup>")
        result = compare(*paths)
        first, nested, display = result["formulas"]
        self.assertEqual(result["source_formulas"], 3)
        self.assertEqual(nested["enclosing_obligations"], ("/article/body[1]/table-wrap[1]",))
        self.assertEqual(display["candidate"]["location"], "display_unresolved")
        self.assertEqual(result["by_role"]["disp-formula"]["candidate"]["axes"]["coverage"], {"unresolved": 1})
        for side, structure in (("baseline", False), ("candidate", True)):
            self.assertEqual(first[side]["axes"], {
                "coverage": True, "visual": None, "meaning": None, "structure": structure,
                "selectable_text": True,
            })

    def test_unsupported_image_review_and_opaque_native_math(self):
        paths = self.setup_pair('<img src="formula.png" alt="sqrt x"/>', COMPLEX, COMPLEX)
        initial = compare(*paths)
        first = initial["formulas"][0]
        self.assertEqual(first["source_support"], "unsupported")
        self.assertEqual(first["baseline"]["representation"], "image")
        self.assertEqual(first["candidate"]["representation"], "native_math")
        self.assertTrue(first["candidate"]["axes"]["structure"])
        self.assertIsNone(first["candidate"]["axes"]["selectable_text"])
        self.assertIsNone(first["baseline"]["axes"]["visual"])
        record = {
            "jats_sha256": initial["jats_sha256"], "epub_sha256": initial["epub_sha256"]["baseline"],
            "ordinal": 1, "axes": {"coverage": True, "visual": True, "meaning": True, "structure": True},
            "evidence": "Rendered image shows the radical bar over x and matches the source formula.",
        }
        reviews = self.root / "reviews.json"

        def check(records):
            reviews.write_text(json.dumps({"version": 1, "reviews": records}))
            return compare(*paths, reviews=reviews)

        reviewed = check([record])["formulas"][0]["baseline"]
        self.assertEqual(reviewed["axes"], {**record["axes"], "selectable_text": False})
        self.assertEqual(reviewed["review"]["evidence"], record["evidence"])
        with self.assertRaisesRegex(ValueError, "Stale"):
            check([{**record, "epub_sha256": "0" * 64}])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            check([record, record])
        with self.assertRaisesRegex(ValueError, "Invalid"):
            check([{**record, "axes": {"visual": 1}}])
        with self.assertRaisesRegex(ValueError, "conflicts"):
            check([{**record, "axes": {"selectable_text": True}}])

    def test_empty_gap_and_wrong_glyphs(self):
        result = compare(*self.setup_pair("", "x<sup>3</sup>"))["formulas"][0]
        self.assertEqual(result["baseline"]["representation"], "empty_gap")
        self.assertIsNone(result["baseline"]["axes"]["visual"])
        self.assertTrue(result["candidate"]["dom_text_present"])
        self.assertFalse(result["candidate"]["axes"]["selectable_text"])
        self.assertIsNone(result["candidate"]["axes"]["meaning"])
