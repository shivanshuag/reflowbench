import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from reflowbench.inline_math import diagnose


LEFT = "This independent relation uses"
RIGHT = "throughout the subsequent derivation."
SCRIPTED = """<msubsup><mi mathvariant="double-struck">R</mi><mi>α</mi>
             <mi>T</mi></msubsup><mo>=</mo>
             <mfrac><mn>1</mn><mn>2</mn></mfrac><mo>−</mo><mi>β</mi>"""


class InlineMathTest(unittest.TestCase):
    def run_formula(self, target, math=SCRIPTED, *, source_copy=False, in_table=False):
        with tempfile.TemporaryDirectory() as temp:
            jats = Path(temp) / "source.xml"
            epub = Path(temp) / "output.epub"
            para = (f'<p>{LEFT} <inline-formula id="e1"><alternatives><graphic/>'
                    f'<math xmlns="http://www.w3.org/1998/Math/MathML">{math}</math>'
                    f'</alternatives></inline-formula> {RIGHT}</p>')
            source = f"<table-wrap>{para}</table-wrap>" if in_table else para
            jats.write_text(f"<article><body>{source}{para if source_copy else ''}</body></article>")
            with ZipFile(epub, "w") as book:
                book.writestr("META-INF/container.xml",
                              '<container><rootfiles><rootfile full-path="text.opf"/></rootfiles></container>')
                book.writestr("text.opf", """
                    <package><manifest>
                    <item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/>
                    <item id="unused" href="unused.xhtml" media-type="application/xhtml+xml"/>
                    </manifest><spine><itemref idref="chapter"/></spine></package>""")
                book.writestr("chapter.xhtml", f"<html><body>{target}</body></html>")
                book.writestr("unused.xhtml", f"<html><body><p>{LEFT} wrong {RIGHT}</p></body></html>")
            return diagnose(jats, epub)["formulas"][0]

    def test_selectable_markup_unicode_and_fraction(self):
        for formula in ("ℝ<sub>α</sub><sup>T</sup> = 1⁄2 − β",
                        "ℝ<sub>α</sub>ᵀ = ½ - β"):
            with self.subTest(formula=formula):
                row = self.run_formula(f"<p>{LEFT} {formula} {RIGHT}</p>")
                self.assertEqual(row["status"], "match")
                self.assertEqual(row["expected"], "ℝ_{α}^{T}=1/2−β")

    def test_glyph_and_attachment_changes(self):
        for formula in ("R<sub>α</sub><sup>T</sup>=1/2−β",
                        "ℝ<sub>a</sub><sup>T</sup>=1/2−β",
                        "ℝ<sub>α</sub>T=1/2−β",
                        "ℝ<sub>α</sub><sup>T=</sup>1/2−β",
                        "<sup>T</sup>ℝ<sub>α</sub>=1/2−β",
                        "ℝ<sub>α</sub><sup>T</sup>=1/2+β",
                        "ℝ<sub>α</sub><sup>T</sup>=2/1−β"):
            with self.subTest(formula=formula):
                self.assertEqual(self.run_formula(f"<p>{LEFT} {formula} {RIGHT}</p>")["status"],
                                 "difference")
        base = "<mi>A</mi><msup><mi>B</mi><mi>T</mi></msup>"
        row = self.run_formula(f"<p>{LEFT} A<sup>T</sup>B {RIGHT}</p>", base)
        self.assertEqual(row["status"], "difference")

    def test_incidental_matches_images_and_duplicate_anchors(self):
        plain = f"<p>{LEFT} <img alt='ℝαT=1/2−β'/> {RIGHT}</p>"
        self.assertEqual(self.run_formula(plain)["status"], "opaque_epub_gap")
        self.assertEqual(self.run_formula(plain * 2)["status"], "ambiguous_anchors")
        self.assertEqual(self.run_formula(plain, source_copy=True)["status"],
                         "ambiguous_source_anchors")
        self.assertEqual(self.run_formula("<p>ℝ<sub>α</sub><sup>T</sup>=1/2−β</p>")["status"],
                         "anchors_not_found")
        self.assertEqual(self.run_formula(f"<p>{LEFT}</p><p>{RIGHT}</p>")["status"],
                         "anchors_out_of_range")

    def test_unsupported_structures_and_non_prose(self):
        for math in ("<msqrt><mi>x</mi></msqrt>",
                     "<msup><mrow><mi>x</mi><mi>y</mi></mrow><mn>2</mn></msup>",
                     "<mfrac><mrow><mi>x</mi><mo>+</mo><mi>y</mi></mrow><mn>2</mn></mfrac>"):
            with self.subTest(math=math):
                self.assertEqual(self.run_formula(f"<p>{LEFT} x {RIGHT}</p>", math)["status"],
                                 "unsupported_source_math")
        self.assertEqual(self.run_formula(f"<p>{LEFT} x {RIGHT}</p>", in_table=True)["status"],
                         "outside_prose")
