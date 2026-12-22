import unittest
from xml.etree import ElementTree as ET

from reflowbench.inline_math import _stream
from reflowbench.math_styles import compare_styled_slot
from reflowbench.reflow_controls import MATH


FORMULA = {
    "mathml": MATH.format(
        '<mi mathvariant="bold-italic">D</mi><mo>=</mo>'
        '<msub><mn mathvariant="bold">1</mn><mrow>'
        '<mi mathvariant="bold-italic">k</mi><mspace width="0.167em"/>'
        '<mi mathvariant="bold-italic">x</mi><mspace width="0.167em"/>'
        '<mi mathvariant="bold-italic">k</mi></mrow></msub><mo>·</mo><mo>∈</mo>'
    ),
}
EQUIVALENT = "<b><i>D</i></b> = <b>1</b><sub><b><i>kxk</i></b></sub>·∈"


class MathStylesTest(unittest.TestCase):
    def compare(self, text, source=FORMULA, *, styled=True):
        node = ET.fromstring(f"<p>{text}</p>")
        tokens = list(_stream(node, identify=True, styles=frozenset() if styled else None))
        return compare_styled_slot(tokens, source)

    def test_explicit_markup_supports_bold_italic_and_bold(self):
        self.assertEqual(self.compare(EQUIVALENT), {"coverage": True, "structure": True})
        self.assertEqual(self.compare(EQUIVALENT, styled=False), {"coverage": False, "structure": False})
        self.assertEqual(self.compare(EQUIVALENT.replace("<b>", "<strong>").replace("</b>", "</strong>")
                                      .replace("<i>", "<em>").replace("</i>", "</em>")),
                         {"coverage": True, "structure": True})

    def test_faces_need_evidence_at_each_source_glyph(self):
        for damaged in (
            "D = 1<sub>kxk</sub>·∈",
            EQUIVALENT.replace("<b><i>D</i></b>", "<b>D</b>"),
            EQUIVALENT.replace("<b>1</b>", "<i>1</i>"),
            EQUIVALENT.replace("<b><i>kxk</i></b>", "<b><i>k</i></b>x<b><i>k</i></b>"),
            EQUIVALENT.replace("<b><i>kxk</i></b>", "<b><i>kxk</i></b>∣"),
        ):
            with self.subTest(damaged=damaged):
                self.assertEqual(self.compare(damaged), {"coverage": False, "structure": False})

    def test_styling_cannot_repair_missing_script_structure(self):
        source = {"mathml": MATH.format(
            '<msub><mi mathvariant="bold-italic">R</mi><mi mathvariant="bold-italic">S</mi></msub>'
        )}
        self.assertEqual(self.compare("<b><i>RS</i></b>", source), {"coverage": True, "structure": False})
        self.assertEqual(self.compare("<b><i>R<sub>S</sub></i></b>", source),
                         {"coverage": True, "structure": True})

    def test_plain_source_allows_typographic_markup_as_before(self):
        source = {"mathml": MATH.format("<mi>x</mi><mo>+</mo><mi>y</mi>")}
        self.assertEqual(self.compare("<b><i>x</i>+y</b>", source), {"coverage": True, "structure": True})

    def test_incidental_italics_do_not_change_plain_glyphs_next_to_required_styles(self):
        source = {"mathml": MATH.format(
            '<msub><mi>Σ</mi><mrow><mi>S</mi><mi>S</mi></mrow></msub><mo>=</mo>'
            '<msub><mi mathvariant="bold-italic">R</mi><mi mathvariant="bold-italic">S</mi></msub>'
        )}
        incidental = "Σ<sub><i>SS</i></sub> = <b><i>RS</i></b>"
        self.assertEqual(self.compare(incidental, source), {"coverage": True, "structure": False})
        self.assertEqual(self.compare(incidental.replace("<b><i>RS</i></b>", "<b>RS</b>"), source),
                         {"coverage": False, "structure": False})
