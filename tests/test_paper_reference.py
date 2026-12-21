import unittest
from xml.etree import ElementTree as ET

from scripts.paper_reference import indexed_paths, text


class PaperReferenceTests(unittest.TestCase):
    def test_mixed_content_uses_semantic_formula_once(self):
        paragraph = ET.fromstring("""
          <p>Given <italic>x</italic><sub>0</sub>, then <inline-formula>
            <alternatives>
              <graphic/>
              <math xmlns="http://www.w3.org/1998/Math/MathML">
                <mfrac><msup><mi>x</mi><mn>2</mn></msup><mi>y</mi></mfrac>
              </math>
            </alternatives>
          </inline-formula> follows.</p>
        """)
        self.assertEqual(text(paragraph), "Given x_{0}, then (x^{2})/(y) follows.")
        self.assertEqual(indexed_paths(paragraph)[paragraph.find("sub")], "/p/sub[1]")

    def test_math_variant_is_inherited_and_can_be_overridden(self):
        paragraph = ET.fromstring("""
          <p><inline-formula><math>
            <mstyle mathvariant="script">
              <mi>B</mi><mo>+</mo><mi mathvariant="normal">x</mi>
              <mi mathvariant="double-struck">R</mi>
            </mstyle>
          </math></inline-formula></p>
        """)
        self.assertEqual(text(paragraph), "ℬ+xℝ")

    def test_unknown_math_variant_fails_explicitly(self):
        node = ET.fromstring(
            '<p><inline-formula><math><mi mathvariant="made-up">B</mi>'
            '</math></inline-formula></p>'
        )
        with self.assertRaisesRegex(ValueError, "Unsupported MathML variant"):
            text(node)

    def test_single_cell_layout_preserves_only_source_delimiters(self):
        node = ET.fromstring("""<p><inline-formula><math><mtable><mtr><mtd>
            <mi>t</mi><mo>∈</mo><mo>[</mo><mn>0</mn><mo>,</mo><mn>1</mn><mo>]</mo>
            </mtd></mtr></mtable></math></inline-formula></p>""")
        self.assertEqual(text(node), "t∈[0,1]")

    def test_multi_cell_layout_and_subscript_padding(self):
        node = ET.fromstring("""<p><inline-formula><math><mtable><mtr>
            <mtd><msub><mi>c</mi><mrow><mi>j</mi><mspace/></mrow></msub></mtd>
            <mtd><mi>t</mi></mtd>
            </mtr></mtable></math></inline-formula></p>""")
        self.assertEqual(text(node), "[ c_{j} | t ]")
