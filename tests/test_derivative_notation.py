"""Exercise derivative slash notation at the located-equation comparison."""

from xml.etree import ElementTree as ET
import unittest

from reflowbench.inline_math import _stream
from reflowbench.placement_math import compare_slot


MATH = '<math xmlns="http://www.w3.org/1998/Math/MathML">{}</math>'
DERIVATIVE = (
    "<mfrac><msup><mi>d</mi><mi>B</mi></msup>"
    "<mrow><mi>d</mi><msup><mi>t</mi><mi>B</mi></msup></mrow></mfrac>"
)
SLASH = "<i>d</i><sup>B</sup>/<i>dt</i><sup>B</sup>"


class DerivativeNotationTest(unittest.TestCase):
    def compare(self, source, observed):
        tokens = list(_stream(ET.fromstring(f"<p>{observed}</p>"), identify=True))
        return compare_slot(tokens, {"mathml": MATH.format(source)})

    def test_accepts_standard_derivative_slash_notation(self):
        equation_end = "<mo>=</mo><msubsup><mi>D</mi><mn>0</mn><mi>B</mi></msubsup>"
        for source, observed in (
            (DERIVATIVE, SLASH),
            (DERIVATIVE, "dᴮ/dtᴮ"),
            (DERIVATIVE, "dᴮ/(dtᴮ)"),
            (DERIVATIVE, MATH.format(DERIVATIVE)),
            (DERIVATIVE, MATH.format(
                "<msup><mi>d</mi><mi>B</mi></msup><mo>/</mo>"
                "<mi>d</mi><msup><mi>t</mi><mi>B</mi></msup>"
            )),
            (DERIVATIVE + equation_end, SLASH + "=D<sub>0</sub><sup>B</sup>"),
            (DERIVATIVE.replace(">d<", ">∂<").replace(">B<", ">2<"), "∂²/∂t²"),
        ):
            with self.subTest(observed=observed):
                self.assertEqual(self.compare(source, observed), {"coverage": True, "structure": True})

    def test_rejects_derivative_changes(self):
        for observed, coverage in (
            ("dB/dtB", True),
            ("d<sub>B</sub>/dt<sup>B</sup>", True),
            ("d<sup>B</sup>/dt<sub>B</sub>", True),
            ("dᴮ/(dt)ᴮ", False),
            (MATH.format(
                "<msup><mi>d</mi><mi>B</mi></msup><mo>/</mo>"
                "<msup><mrow><mi>d</mi><mi>t</mi></mrow><mi>B</mi></msup>"
            ), True),
            ("dᴮ/dt²", False),
            ("dᴮ/dt", False),
            ("dᴮ/tᴮ", False),
            ("dᴮ/dxᴮ", False),
            ("dtᴮ/dᴮ", False),
            ("dᴮ/dutᴮ", False),
        ):
            with self.subTest(observed=observed):
                self.assertEqual(self.compare(DERIVATIVE, observed),
                                 {"coverage": coverage, "structure": False})

    def test_keeps_grouping_for_other_quotients(self):
        ordinary = "<mfrac><mi>a</mi><mrow><mi>b</mi><mi>c</mi></mrow></mfrac>"
        for source, observed in (
            (ordinary, "a/bc"),
            (DERIVATIVE.replace("<mi>d</mi>", "<mi>a</mi>", 1), "aᴮ/dtᴮ"),
            (DERIVATIVE.replace("<mi>B</mi>", "<mi>C</mi>", 1), "dᶜ/dtᴮ"),
            (DERIVATIVE.replace("<mfrac>", '<mfrac linethickness="0">'), "dᴮ/dtᴮ"),
            (DERIVATIVE + "<mi>x</mi>", "dᴮ/dtᴮx"),
            (DERIVATIVE + "<mo>/</mo><mi>x</mi>", "dᴮ/dtᴮ/x"),
        ):
            with self.subTest(observed=observed):
                self.assertIs(self.compare(source, observed)["structure"], False)
        self.assertEqual(self.compare(ordinary, "a/(bc)"), {"coverage": True, "structure": True})
