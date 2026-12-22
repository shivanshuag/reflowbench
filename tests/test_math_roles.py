from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.reflow_controls import MATH, write_epub
from scripts.math_roles import bind_roles, replay
from scripts.reviewed_comparison import digest


class MathRolesReplayTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "control.epub"
        self.before = "The measured quantity follows this relation: "
        self.after = ". The resulting coefficient measures the relationship."
        expected = "MI=(Deviance)/(2N)"
        self.formula = {
            "id": "fraction", "kind": "inline-math", "anchor": "p",
            "offset": len(self.before), "end": len(self.before) + len(expected), "text": expected,
            "mathml": MATH.format(
                "<mi>MI</mi><mo>=</mo><mfrac><mi>Deviance</mi><mrow><mn>2</mn><mi>N</mi></mrow></mfrac>"
            ),
        }
        self.graph = {"nodes": [
            {"id": "p", "kind": "paragraph", "text": self.before + expected + self.after},
            self.formula,
        ]}
        self.annotation = {"named_numerator": [3, "Deviance"]}

    def paragraph(self, spelling):
        return f"<p>{self.before}{spelling}{self.after}</p>"

    def check(self, html):
        write_epub(self.path, html)
        return replay(self.path, self.graph, {"fraction": self.annotation})["fraction"]

    def test_experimental_pass_preserves_standard_verdict(self):
        scored = self.check(self.paragraph("MI = Deviance/(2N)"))
        self.assertEqual(scored["status"], "recognized")
        self.assertFalse(scored["original"]["structure"])
        self.assertFalse(scored["standard_at_location"]["structure"])
        self.assertEqual(self.check(self.paragraph("MI=(Deviance)/(2N)"))["status"], "standard_match")

    def test_rejects_grouping_losses_and_substitutions(self):
        for spelling in ("MI=Deviance/2N", "MI=Deviance/(2M)", "MI=Deviance/(2<sup>N</sup>)",
                         "MI=D eviance/(2N)"):
            with self.subTest(spelling=spelling):
                self.assertEqual(self.check(self.paragraph(spelling))["status"], "different")

    def test_replays_only_the_complete_conditional_call(self):
        expected = "H(CEP|SEP)"
        self.annotation = {"conditional_bar_at": 5}
        self.formula.update({
            "end": len(self.before) + len(expected), "text": expected,
            "mathml": MATH.format("<mi>H</mi><mo>(</mo><mi>CEP</mi><mo>|</mo><mi>SEP</mi><mo>)</mo>"),
        })
        self.graph["nodes"][0]["text"] = self.before + expected + self.after
        self.assertEqual(self.check(self.paragraph("H (CEP ∣ SEP)"))["status"], "recognized")
        for spelling in ("H(CEP SEP)", "H(CEP∣SEP", "H(C EP∣SEP)", "H(CEP‖SEP)"):
            with self.subTest(spelling=spelling):
                self.assertEqual(self.check(self.paragraph(spelling))["status"], "different")

    def test_rejects_repeated_or_unrelated_context(self):
        html = self.paragraph("MI=Deviance/(2N)")
        self.assertEqual(self.check(html + self.paragraph("MI=Deviance/(2M)"))["status"], "unlocated")
        self.assertEqual(self.check("<p>MI=Deviance/(2N)</p>")["status"], "unlocated")
        self.graph["nodes"] += [
            dict(self.graph["nodes"][0], id="p2"),
            dict(self.formula, id="fraction2", anchor="p2"),
        ]
        self.assertEqual(self.check(html)["status"], "unlocated")

    def test_role_requires_source_and_mathml_pins(self):
        metadata = {"source_sha256": "source", "reference_sha256": "reference"}
        roles = {**metadata, "version": 1, "slots": {"fraction": {
            **self.annotation, "mathml_sha256": digest(self.formula["mathml"].encode()),
        }}}
        self.assertEqual(bind_roles(roles, {"math": [self.formula]}, metadata), {"fraction": self.annotation})
        with self.assertRaisesRegex(ValueError, "source_sha256"):
            bind_roles(roles, {"math": [self.formula]}, {**metadata, "source_sha256": "changed"})
        with self.assertRaisesRegex(ValueError, "MathML"):
            bind_roles(roles, {"math": [{**self.formula, "mathml": MATH.format("<mi>x</mi>")}]}, metadata)
