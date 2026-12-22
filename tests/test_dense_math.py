from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from reflowbench.dense_math import assess_dense_math
from reflowbench.reflow_controls import MATH, write_epub


LEFT = "The measured signal at this point uses "
RIGHT = " throughout the remaining observation period."


def assessment(tmp_path, formulas, separators, bodies, baseline=None):
    text, equations = LEFT, []
    for formula, separator in zip(formulas, [*separators, ""], strict=True):
        start = len(text)
        text += formula
        equations.append({
            "id": formula,
            "anchor": "source",
            "kind": "inline-math",
            "offset": start,
            "end": len(text),
            "text": formula,
            "mathml": MATH.format(f"<mi>{formula}</mi>"),
        })
        text += separator
    nodes = [{"id": "source", "kind": "paragraph", "text": text + RIGHT}, *equations]
    path = tmp_path / "test.epub"
    write_epub(path, "".join(bodies))
    if baseline is None:
        baseline = {formula: dict.fromkeys(("placement", "coverage", "structure")) for formula in formulas}
    return assess_dense_math(path, {"nodes": nodes}, baseline)


class DenseMathTest(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)

    def test_oversized_duplicate_context_blocks_individual_credit(self):
        good = f"<p>{LEFT}a, then b{RIGHT}</p>"
        duplicate = f"<p>{LEFT}<img src='unavailable.svg' />{'z' * 200}, then b{RIGHT}</p>"
        report = assessment(self.directory, ["a", "b"], [", then "], [good, duplicate])
        self.assertEqual(report, {"slots": {}, "groups": []})

    def test_native_math_boundaries_can_split_whitespace_only_group(self):
        native = "".join(MATH.format(f"<mi>{glyph}</mi>") for glyph in "ab")
        report = assessment(self.directory, ["a", "b"], [" "], [f"<p>{LEFT}{native}{RIGHT}</p>"])
        self.assertEqual(report["slots"], {
            key: dict.fromkeys(("placement", "coverage", "structure"), True) for key in ("a", "b")
        })
        self.assertEqual(report["groups"][0]["status"], "unique_split")

    def test_independent_slot_remains_resolvable_in_ambiguous_group(self):
        report = assessment(self.directory, ["a", "b", "c"], [", then ", " "],
                            [f"<p>{LEFT}a, then b c{RIGHT}</p>"])
        self.assertEqual(report["slots"], {"a": {"placement": True, "coverage": True, "structure": True}})
        self.assertEqual(report["groups"][0]["status"], "ambiguous_split")
        self.assertEqual(report["groups"][0]["resolved_slot_ids"], ["a"])

    def test_any_prior_joint_failure_is_preserved(self):
        baseline = {
            "a": {"placement": True, "coverage": False, "structure": None},
            "b": {"placement": None, "coverage": None, "structure": None},
        }
        report = assessment(self.directory, ["a", "b"], [", then "],
                            [f"<p>{LEFT}a, then b{RIGHT}</p>"], baseline)
        self.assertEqual(report["slots"], {"b": {"placement": True, "coverage": True, "structure": True}})
        self.assertEqual(baseline["a"], {"placement": True, "coverage": False, "structure": None})
