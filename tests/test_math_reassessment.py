from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from reflowbench.math_reassessment import reassess_inline_math
from reflowbench.reflow_controls import write_epub


LEFT = "The report describes the resulting species "
RIGHT = " before the final measurement was recorded."
UNKNOWN = {"placement": None, "coverage": None, "structure": None, "joint": None}
DAMAGED = {"placement": True, "coverage": True, "structure": False, "joint": False}
PRESERVED = dict.fromkeys(UNKNOWN, True)


def graph(left, formulas, right):
    text = left
    equations = []
    for label, markup, separator in formulas:
        equations.append({"id": f"m{len(equations)}", "kind": "inline-math", "anchor": "p",
                          "text": label, "offset": len(text), "end": len(text) + len(label),
                          "mathml": f'<math xmlns="http://www.w3.org/1998/Math/MathML">{markup}</math>'})
        text += label + separator
    return [{"id": "p", "kind": "paragraph", "text": text + right}, *equations]


class MathReassessmentTests(TestCase):
    def assess_epub(self, body, nodes, strict):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "book.epub"
            write_epub(path, body)
            return reassess_inline_math(path, nodes, strict)

    def test_named_script_requires_explicit_complete_attachment(self):
        markup = "<msup><mtext>Zn</mtext><mrow><mn>2</mn><mo>+</mo></mrow></msup>"
        nodes = graph(LEFT, [("Zn^{2+}", markup, "")], RIGHT)
        for actual, expected in [
            ("Zn<sup>2+</sup>", PRESERVED),
            ("Zn²⁺", PRESERVED),
            ("Zn<sup>2</sup>+", DAMAGED),
            ("Zn<sub>2+</sub>", DAMAGED),
            ("Zn2+", DAMAGED),
            ("ZN<sup>2+</sup>", DAMAGED),
            ("Z n<sup>2+</sup>", DAMAGED),
            ("Zn <sup>2+</sup>", DAMAGED),
            ("Zn<sup>+2</sup>", DAMAGED),
            ("Z<sup>2+</sup>n", DAMAGED),
            ('Zn<img alt="2+" src="x.png"/>', DAMAGED),
        ]:
            with self.subTest(actual=actual):
                strict = {"m0": {"after": DAMAGED}}
                original = deepcopy(strict)
                new = self.assess_epub(f"<p>{LEFT}{actual}{RIGHT}</p>", nodes, strict)
                self.assertEqual(new["m0"]["after"], expected)
                self.assertEqual(strict, original)

    def test_wrapped_context_can_expose_flattened_script(self):
        markup = "<msub><mi>Flux</mi><mn>7</mn></msub>"
        nodes = graph(LEFT, [("Flux_{7}", markup, "")], RIGHT)
        body = f"<p>{LEFT}Flux7 before the final measure-</p><p>ment was recorded.</p>"
        row = self.assess_epub(body, nodes, {"m0": {"after": UNKNOWN}})["m0"]
        self.assertEqual(row["after"], DAMAGED)
        self.assertEqual(row["evidence"]["status"], "changed_notation_structure")

    def test_short_boundary_requires_exact_unfenced_payload(self):
        markup = ("<mrow><mi>b</mi><mo>=</mo><mo>{</mo><mn>3</mn><mo>,</mo><mn>4</mn>"
                  "<mo>,</mo><mo>…</mo><mo>,</mo><mn>9</mn><mo>}</mo></mrow>")
        nodes = graph(LEFT, [("a", "<mi>a</mi>", " then "), ("b={3,4,…,9}", markup, "")], RIGHT)
        for observed, reason in [
            ("<i>b</i> = 3, 4, . . . , 9", "missing_set_delimiters"),
            ("b = 3, 4, . . . , 8", "no_decisive_evidence"),
            ("b = {3, 4, . . . , 9}", "no_decisive_evidence"),
        ]:
            with self.subTest(observed=observed):
                body = (f"<p>Moved characters interrupt the earlier context {{ }} a then {observed}{RIGHT}</p>"
                        "<p>Unrelated wording then changing direction.</p>")
                strict = {key: {"after": UNKNOWN} for key in ("m0", "m1")}
                row = self.assess_epub(body, nodes, strict)["m1"]
                self.assertEqual(row["evidence"]["status"], reason)
                expected = {"placement": True, "coverage": False, "structure": False, "joint": False}
                self.assertEqual(row["after"], expected if reason == "missing_set_delimiters" else UNKNOWN)

    def test_duplicate_context_blocks_named_script_change(self):
        left = "La solución conserva el valor "
        right = " en todas las mediciones registradas."
        nodes = graph(left, [("Ab_{3}", "<msub><mi>Ab</mi><mn>3</mn></msub>", "")], right)
        body = f"<p>{left}Ab<sub>3</sub>{right}</p><p>{left}Ab3{right}</p>"
        new = self.assess_epub(body, nodes, {"m0": {"after": DAMAGED}})
        self.assertEqual(new["m0"]["after"], DAMAGED)
