from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.dense_math import assess_dense_math
from reflowbench.reflow_controls import MATH, score_placements, write_epub


LEFT = "The observed signal at the first evaluation was "
RIGHT = " throughout the subsequent measurement period."
AXES = ("placement", "coverage", "structure")


def paragraph(formulas, separators, *, identifier="p"):
    """Build source obligations directly from literal source offsets."""
    text = LEFT
    slots = []
    for index, (literal, markup) in enumerate(formulas):
        start = len(text)
        text += literal
        slots.append({
            "id": f"{identifier}-{index + 1}",
            "kind": "inline-math",
            "anchor": identifier,
            "offset": start,
            "end": len(text),
            "text": literal,
            "mathml": MATH.format(markup),
        })
        if index < len(separators):
            text += separators[index]
    return [{"id": identifier, "kind": "paragraph", "text": text + RIGHT}, *slots]


class DenseAdversarialTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "control.epub"
        self.nodes = paragraph([
            ("x₁−2", "<msub><mi>x</mi><mn>1</mn></msub><mo>−</mo><mn>2</mn>"),
            ("y²+3", "<msup><mi>y</mi><mn>2</mn></msup><mo>+</mo><mn>3</mn>"),
        ], [" and "])

    def assess(self, contents, *, nodes=None, prefix="", suffix=""):
        graph = {"nodes": self.nodes if nodes is None else nodes}
        write_epub(self.path, f"<p>{prefix}{LEFT}{contents}{RIGHT}</p>{suffix}")
        baseline = score_placements(self.path, graph, objective=True, exact_prose_windows=True,
                                    text_prose_windows=True)
        result = assess_dense_math(self.path, graph, baseline)
        for slot_id, row in result["slots"].items():
            self.assertIn(slot_id, baseline)
            for axis in AXES:
                if baseline[slot_id][axis] is not None:
                    self.assertEqual(row[axis], baseline[slot_id][axis])
        return baseline, result

    def assert_dense_passes(self, contents, *, nodes=None, prefix=""):
        baseline, result = self.assess(contents, nodes=nodes, prefix=prefix)
        self.assertTrue(all(row["placement"] is None for row in baseline.values()))
        self.assertEqual(result["slots"], {
            slot_id: dict.fromkeys(AXES, True) for slot_id in baseline
        })
        self.assertTrue(any(group["status"] == "unique_split" for group in result["groups"]))

    def test_valid_script_spelling_and_minus_alternatives(self):
        for contents in ("x₁−</p><p>2 and y²+3", "x<sub>1</sub>-</p><p>2 and y<sup>2</sup>+3",
                         "x₁–</p><p>2 and y²+3"):
            with self.subTest(contents=contents):
                self.assert_dense_passes(contents)

    def test_valid_fraction_alternative(self):
        nodes = paragraph([
            ("a/b", "<mfrac><mi>a</mi><mi>b</mi></mfrac>"),
            ("u²", "<msup><mi>u</mi><mn>2</mn></msup>"),
        ], [", where "])
        self.assert_dense_passes("a/</p><p>b, where u<sup>2</sup>", nodes=nodes)

    def test_attached_superscript_can_be_part_of_the_literal_delimiter(self):
        nodes = paragraph([("α", "<mi>α</mi>"), ("∈", "<mo>∈</mo>")], ["² + "])
        for contents in ("α² + ∈", "α<sup>2</sup> + ∈"):
            with self.subTest(contents=contents):
                self.assert_dense_passes(contents, nodes=nodes, prefix="The supplied note confirms this. ")

    def test_explicit_typeface_can_be_required_inside_the_dense_window(self):
        nodes = paragraph([
            ("𝐱ᵢ", '<msub><mi mathvariant="bold">x</mi><mi>i</mi></msub>'),
            ("y", "<mi>y</mi>"),
        ], [" and "])
        prefix = "The supplied note confirms this. "
        self.assert_dense_passes("<b>x</b><sub>i</sub> and y", nodes=nodes, prefix=prefix)
        _, result = self.assess("x<sub>i</sub> and y", nodes=nodes, prefix=prefix)
        self.assertEqual(result["slots"]["p-1"], {"placement": True, "coverage": False, "structure": False})

    def test_moved_duplicated_and_changed_glyphs_fail_coverage_and_structure(self):
        for first, second, damaged in (
            ("y²+</p><p>3", "x₁−2", {"p-1", "p-2"}),
            ("x₁−</p><p>2 x₁−2", "y²+3", {"p-1"}),
            ("x₁−</p><p>2", "y²+3 y²+3", {"p-2"}),
            ("x₁+</p><p>2", "y²−3", {"p-1", "p-2"}),
            ("x₁</p><p>2", "y²+3", {"p-1"}),
            ("x₁−−</p><p>2", "y²+3", {"p-1"}),
            ("x₁</p><p>2", "y²−+3", {"p-1", "p-2"}),
            ("x₁×</p><p>2", "y²+3", {"p-1"}),
            ("x₁−</p><p>2", "y²+3∣", {"p-2"}),
            ("x₁−</p><p>2 ∣", "y²+3", {"p-1"}),
        ):
            contents = f"{first} and {second}"
            with self.subTest(contents=contents):
                _, result = self.assess(contents)
                self.assertEqual(result["slots"], {
                    slot: {"placement": True, "coverage": slot not in damaged, "structure": slot not in damaged}
                    for slot in ("p-1", "p-2")
                })

    def test_missing_slot_is_a_failure_with_unique_boundaries(self):
        _, result = self.assess("x₁−</p><p>2 and")
        self.assertEqual(result["slots"], {
            "p-1": dict.fromkeys(AXES, True),
            "p-2": dict.fromkeys(AXES, False),
        })

    def test_script_role_and_attachment_errors_fail_structure(self):
        for bad_slot, contents in (
            ("p-1", "x<sup>1</sup>−</p><p>2 and y²+3"),
            ("p-2", "x₁−</p><p>2 and y<sub>2</sub>+3"),
            ("p-2", "x₁−</p><p>2 and y2+3"),
            ("p-2", "x₁−</p><p>2 and y2<sup>+</sup>3"),
        ):
            with self.subTest(contents=contents):
                _, result = self.assess(contents)
                self.assertEqual(result["slots"][bad_slot], {
                    "placement": True, "coverage": True, "structure": False,
                })

    def test_indistinguishable_cuts_leave_slots_uncredited(self):
        nodes = paragraph([("x", "<mi>x</mi>"), ("x", "<mi>x</mi>")], [" "])
        _, result = self.assess("x x x", nodes=nodes)
        self.assertFalse(result["slots"])
        self.assertTrue(any(group["status"] == "ambiguous_split" for group in result["groups"]))

    def test_two_placements_of_the_same_prose_delimiter_remain_ambiguous(self):
        _, result = self.assess("x₁−</p><p>2 and y²+3 and q")
        self.assertFalse(result["slots"])
        self.assertTrue(any(group["status"] == "ambiguous_split" for group in result["groups"]))

    def test_duplicate_observed_context_cannot_break_tie_by_formula_similarity(self):
        _, result = self.assess("x₁−</p><p>2 and y²+3",
                                suffix=f"<p>{LEFT}x₁×</p><p>2 and y²+3{RIGHT}</p>")
        self.assertFalse(result["slots"])

    def test_duplicate_source_context_cannot_break_tie_by_formula_similarity(self):
        alternate = paragraph([("s", "<mi>s</mi>"), ("t", "<mi>t</mi>")], [" and "], identifier="q")
        _, result = self.assess("x₁−</p><p>2 and y²+3", nodes=[*self.nodes, *alternate])
        self.assertFalse(result["slots"])
