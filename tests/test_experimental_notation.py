"""Keep the reviewed notation equivalences explicit and local."""

from xml.etree import ElementTree as ET
import unittest

from reflowbench.inline_math import _stream
from reflowbench.placement_math import compare_slot, matches_experimental_notation


MATH = '<math xmlns="http://www.w3.org/1998/Math/MathML">{}</math>'
DEVIANCE = "<mi>MI</mi><mo>=</mo><mfrac><mi>Deviance</mi><mrow><mn>2</mn><mi>N</mi></mrow></mfrac>"
ENTROPY = "<mi>H</mi><mo>(</mo><mi>CEP</mi><mo>|</mo><mi>SEP</mi><mo>)</mo>"


class ExperimentalNotationTest(unittest.TestCase):
    def matches(self, source, candidate, **annotation):
        tokens = list(_stream(ET.fromstring(f"<p>{candidate}</p>"), identify=True))
        return matches_experimental_notation(tokens, {"mathml": MATH.format(source)}, **annotation)

    def test_reviewed_alternates_require_opt_in(self):
        for source, candidate, annotation in (
            (DEVIANCE, "<i>MI</i> = <i>Deviance/(2N)</i>", {"named_numerator": (3, "Deviance")}),
            (ENTROPY, "<i>H</i> (<i>CEP</i>∣<i>SEP</i>)", {"conditional_bar_at": 5}),
            (DEVIANCE.replace("Deviance", "Variance"), "MI=Variance/(2N)",
             {"named_numerator": (3, "Variance")}),
            (ENTROPY.replace("CEP", "X").replace("SEP", "Y"), "H(X∣Y)", {"conditional_bar_at": 3}),
        ):
            with self.subTest(candidate=candidate):
                tokens = list(_stream(ET.fromstring(f"<p>{candidate}</p>"), identify=True))
                obligation = {"mathml": MATH.format(source)}
                self.assertFalse(compare_slot(tokens, obligation)["structure"])
                self.assertFalse(matches_experimental_notation(tokens, obligation))
                self.assertTrue(matches_experimental_notation(tokens, obligation, **annotation))

    def test_word_numerator_keeps_the_original_denominator(self):
        for source, candidate in (
            (DEVIANCE, "MI=Deviance/(2M)"),
            (DEVIANCE, "MI=Deviance/2N"),
            (DEVIANCE, "MI=D eviance/(2N)"),
            (DEVIANCE, "MI=Devіance/(2N)"),
            (DEVIANCE, "MI=Deviance/(2N]"),
            (DEVIANCE, "MI=Deviance/(2<sup>N</sup>)"),
            (DEVIANCE, "MI=Deviance/(2N)<sup>2</sup>"),
            (DEVIANCE.replace("Deviance", "abc"), "MI=abc/(2N)"),
        ):
            with self.subTest(candidate=candidate):
                self.assertFalse(self.matches(source, candidate, named_numerator=(3, "Deviance")))

    def test_conditional_bar_requires_the_complete_entropy_call(self):
        for source, candidate, index in (
            (ENTROPY, "H(CEP∣SES)", 5),
            (ENTROPY, "H(C E P∣SEP)", 5),
            (ENTROPY, "H(CEP<sup>∣</sup>SEP)", 5),
            (ENTROPY, "H(CEP‖SEP)", 5),
            (ENTROPY, "H(CEP∣SEP)", 4),
            ("<mi>a</mi><mo>|</mo><mi>b</mi>", "a∣b", 1),
            ("<mo>{</mo><mi>x</mi><mo>|</mo><mi>P(x)</mi><mo>}</mo>", "{x∣P(x)}", 2),
        ):
            with self.subTest(candidate=candidate):
                self.assertFalse(self.matches(source, candidate, conditional_bar_at=index))

    def test_unbalanced_fraction_operand_abstains(self):
        source = DEVIANCE.replace("<mn>2</mn>", "<mo>(</mo><mn>2</mn>")
        self.assertFalse(self.matches(source, "MI=Deviance/((2N)",
                                      named_numerator=(3, "Deviance")))

    def test_annotated_fraction_preserves_script_roles(self):
        source = DEVIANCE.replace("<mn>2</mn>", "<msup><mn>2</mn><mn>3</mn></msup>")
        self.assertTrue(self.matches(source, "MI = Deviance / (2<sup>3</sup>N)",
                                     named_numerator=(3, "Deviance")))
        self.assertFalse(self.matches(source, "MI = Deviance / (2<sub>3</sub>N)",
                                      named_numerator=(3, "Deviance")))
        tokens = [(char, ("unknown",) if char == "3" else ()) for char in "MI=Deviance/(23N)"]
        self.assertFalse(matches_experimental_notation(
            tokens, {"mathml": MATH.format(source)}, named_numerator=(3, "Deviance")
        ))

    def test_unsupported_annotations_and_math_variants_abstain(self):
        self.assertFalse(self.matches(DEVIANCE, "MI=Deviance/(2N)", named_numerator=(3,)))
        self.assertFalse(self.matches(ENTROPY, "H(CEP∣SEP)", conditional_bar_at="5"))
        styled = ENTROPY.replace("<mi>CEP</mi>", '<mi mathvariant="bold">CEP</mi>')
        self.assertFalse(self.matches(styled, "H(CEP∣SEP)", conditional_bar_at=5))
