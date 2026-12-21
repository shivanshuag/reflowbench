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

    def epub(self, name, formula, *, body=None):
        path = self.root / name
        with ZipFile(path, "w") as book:
            book.writestr("META-INF/container.xml", '<container><rootfile full-path="main.opf"/></container>')
            book.writestr("main.opf", '<package><manifest><item id="item" href="page.xhtml" '
                          'media-type="application/xhtml+xml"/></manifest>'
                          '<spine><itemref idref="item"/></spine></package>')
            if body is None:
                body = f"<p>{LEFT} {formula} {RIGHT}</p>"
            book.writestr("page.xhtml", f"<html><body>{body}</body></html>")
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


    def test_objective_display_bracket_image_and_misattached_script(self):
        source = self.root / "source.xml"
        source.write_text(f"<article><body><p>{LEFT}</p><disp-formula>{SIMPLE}"
                          f"<label>(7)</label></disp-formula><p>{RIGHT}</p></body></article>")
        before, after = f"<p>{LEFT}</p>", f"<p>{RIGHT}</p>"
        baseline = self.epub("baseline.epub", "", body=f'{before}<p><img alt="x2"/> (7)</p>{after}')
        candidate = self.epub("candidate.epub", "", body=f"{before}<p>x<sub>2</sub> (7)</p>{after}")
        row = compare(source, baseline, candidate, objective=True)["formulas"][0]
        self.assertEqual(row["baseline"]["location"], "display_bracket")
        self.assertEqual(row["baseline"]["representation"], "image")
        self.assertFalse(row["baseline"]["axes"]["selectable_text"])
        self.assertIsNone(row["baseline"]["axes"]["visual"])
        self.assertTrue(row["candidate"]["axes"]["selectable_text"])
        self.assertFalse(row["candidate"]["axes"]["structure"])
        self.assertIsNone(row["candidate"]["axes"]["meaning"])

    def test_objective_rejects_two_display_blocks_and_hidden_duplicate(self):
        source = self.root / "source.xml"
        source.write_text(f'<article><body><p>{LEFT}</p><disp-formula id="eq">{SIMPLE}'
                          f'</disp-formula><p>{RIGHT}</p></body></article>')
        before, after = f"<p>{LEFT}</p>", f"<p>{RIGHT}</p>"
        baseline = self.epub("baseline.epub", "", body=f"{before}<p>y</p><p>x²</p>{after}")
        candidate = self.epub("candidate.epub", "", body='<div hidden="hidden"><p id="eq">x²</p></div>')
        row = compare(source, baseline, candidate, objective=True)["formulas"][0]
        for side in ("baseline", "candidate"):
            self.assertEqual(row[side]["location"], "display_unresolved")
            self.assertIsNone(row[side]["axes"]["selectable_text"])

    def test_objective_rejects_reuse_of_one_inline_gap(self):
        source = self.root / "source.xml"
        source.write_text(f"<article><body><p>{LEFT}<inline-formula>{SIMPLE}"
                          f"</inline-formula>{RIGHT}</p>"
                          f"<p>In {LEFT}<inline-formula>{SIMPLE}</inline-formula>{RIGHT}</p>"
                          "</body></article>")
        epub = self.epub("epub.epub", "", body=f"<p>In {LEFT} x² {RIGHT}</p>")
        rows = compare(source, epub, epub, objective=True)["formulas"]
        self.assertEqual([row["candidate"]["location"] for row in rows], ["shared_epub_span"] * 2)
        self.assertTrue(all(row["candidate"]["axes"]["selectable_text"] is None for row in rows))
