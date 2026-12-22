"""Guard public calibration denominators and the private-input replay contract."""

from collections import Counter
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from reflowbench.semantic_reference import ReferenceError, digest
from scripts import calibration_pilot as pilot
from scripts.calibration_controls import math_control, subtle_controls

DOCS = Path(__file__).resolve().parents[1] / "docs"


class CalibrationTest(unittest.TestCase):
    def test_reject_unpinned_sources_before_scoring(self):
        with patch.object(pilot, "digest", return_value="other"):
            with self.assertRaisesRegex(ReferenceError, "source PDF"):
                pilot.evaluate(None, None, {"pdf_sha256": "pinned"}, {}, [], {})

    def test_correction_preserves_original_and_requires_matching_source_span(self):
        graph = {"pdf_sha256": "pdf", "nodes": [
            {"id": "p", "text": "Compare f(y)."},
            {"id": "x", "anchor": "p", "text": "f(y)", "kind": "inline-math",
             "offset": 8, "end": 12, "page": 3, "mathml": "old"},
        ]}
        change = {"id": "x", "page": 3, "reason": "Closing sign is visible.",
                  "previous_mathml_sha256": pilot.bundle.digest(b"old"), "bbox": [0, 0, 1, 1],
                  "mathml": '<math xmlns="http://www.w3.org/1998/Math/MathML"><mi>f</mi>'
                            '<mo>(</mo><mi>y</mi><mo>)</mo></math>'}
        review = {"pdf_sha256": "pdf", "effective_sha256": "graph", "corrections": [change]}
        updated = pilot.reviewed_math(graph, review, "graph")
        self.assertEqual(updated["nodes"][1]["mathml"], change["mathml"])
        self.assertEqual(graph["nodes"][1]["mathml"], "old")
        with self.assertRaises(ReferenceError):
            pilot.reviewed_math(graph, review, "different")
        change["mathml"] = change["mathml"].replace(">y<", ">z<")
        with self.assertRaises(ReferenceError):
            pilot.reviewed_math(graph, review, "graph")

    def test_source_control_distinguishes_inline_replacement(self):
        graph = {"nodes": [
            {"id": "a", "kind": "paragraph", "text": "From x we obtain the formula."},
            {"id": "m", "kind": "inline-math", "anchor": "a", "text": "x",
             "offset": 5, "end": 6,
             "mathml": '<math xmlns="http://www.w3.org/1998/Math/MathML"><mi>x</mi></math>'},
        ]}
        control = math_control(graph)
        self.assertEqual(control["intact"]["passed"], 1)
        self.assertEqual(control["substituted"]["failed"], 1)

    def test_subtle_controls_reject_one_change_and_preserve_neighbors(self):
        cases = (
            ("x2", "<msup><mi>x</mi><mn>2</mn></msup>"),
            ("y1", "<msub><mi>y</mi><mn>1</mn></msub>"),
            ("a−b", "<mi>a</mi><mo>−</mo><mi>b</mi>"),
            ("p=q", "<mi>p</mi><mo>=</mo><mi>q</mi>"),
            ("rs", "<mfrac><mi>r</mi><mi>s</mi></mfrac>"),
            ("tt", "<mfrac><mi>t</mi><mi>t</mi></mfrac>"),
            ("u", "<mi>u</mi>"),
        )
        paragraph = {"id": "p", "kind": "paragraph", "text": "The recorded expressions are "}
        nodes = [paragraph]
        for index, (text, markup) in enumerate(cases):
            offset = len(paragraph["text"])
            paragraph["text"] += text + f" for observation {index}; "
            mathml = f'<math xmlns="http://www.w3.org/1998/Math/MathML">{markup}</math>'
            nodes.append({"id": str(index), "kind": "inline-math", "anchor": "p", "text": text,
                          "offset": offset, "end": offset + len(text), "mathml": mathml})
        graph = {"nodes": nodes}
        self.assertEqual(math_control(graph)["intact"]["passed"], len(cases))
        controls = subtle_controls(graph)
        for kind, changed in (("script_role", 2), ("operator", 2), ("fraction_order", 1)):
            with self.subTest(kind=kind):
                self.assertEqual(controls[kind]["changed"],
                                 {"expected": changed, "passed": 0, "failed": changed, "unassessed": 0})
                unchanged = len(cases) - changed
                self.assertEqual(controls[kind]["unchanged"],
                                 {"expected": unchanged, "passed": unchanged, "failed": 0, "unassessed": 0})

    def test_joint_math_confirmation_requires_all_three_axes(self):
        identifiers = ("intact", "fused", "unknown", "failed_unknown", "missing")
        graph = {"nodes": [{"id": "prose", "kind": "inline-math"}] + [
            {"id": key, "kind": "inline-math", "cell": {}} for key in identifiers
        ]}
        slots = {
            "intact": {"placement": True, "coverage": True, "structure": True},
            "fused": {"placement": False, "coverage": True, "structure": True},
            "unknown": {"placement": True, "coverage": True, "structure": None},
            "failed_unknown": {"placement": None, "coverage": False, "structure": None},
        }
        with patch.object(pilot, "score_placements", return_value=slots):
            counts = pilot.math_counts(None, graph, objective=True)
        self.assertEqual(counts["table_cells"]["dimensions"]["joint"], {
            "pass": 1, "fail": 2, "unassessed": 2, "not_applicable": 0, "denominator": 3,
        })
        self.assertEqual(counts["table_cells"]["dimensions"]["structure"]["pass"], 2)
        self.assertEqual(counts["running_text"]["dimensions"]["joint"]["unassessed"], 1)
        for section in counts.values():
            self.check_formula_audit(section)

    def test_formula_audit_exposes_a_replacement_pass_with_equal_totals(self):
        graph = {"nodes": [{"id": key, "kind": "inline-math"} for key in ("first", "second")]}
        passed = dict.fromkeys(pilot.MATH_AXES, True)
        with patch.object(pilot, "score_placements", side_effect=[{"first": passed}, {"second": passed}]):
            original = pilot.math_counts(None, graph, objective=True)["running_text"]
            changed = pilot.math_counts(None, graph, objective=True)["running_text"]
        self.assertEqual(original["dimensions"], changed["dimensions"])
        key = "placement=pass, coverage=pass, structure=pass"
        self.assertEqual(original["formula_ids_by_verdict"][key], ["first"])
        self.assertEqual(changed["formula_ids_by_verdict"][key], ["second"])
        for values in (original, changed):
            self.check_formula_audit(values)
        with patch.object(pilot, "score_placements", return_value={"first": passed}):
            legacy = pilot.math_counts(None, graph, objective=False)
        self.assertNotIn("formula_ids_by_verdict", legacy["running_text"])
        self.assertNotIn("formula_ids_by_verdict", legacy["table_cells"])

    def test_published_calibration(self):
        result = json.loads((DOCS / "calibration5.json").read_bytes())
        self.assertEqual(result["bundle_sha256"], pilot.BUNDLE_PIN)
        for name, key in (("math-corrections5", "math_corrections"), ("reading5", "reading_baseline"), ("placement5", "placement_baseline"),
                          ("placement-rules5", "placement_rules")):
            self.assertEqual(result[key + "_sha256"], digest(DOCS / f"{name}.json"))
        baseline = json.loads((DOCS / "reading5.json").read_bytes())["documents"]
        self.assertEqual(result["documents"].keys(), baseline.keys())
        for doc, tools in baseline.items():
            self.assertEqual(result["documents"][doc].keys(), tools.keys())
            for tool, reference in tools.items():
                row = result["documents"][doc][tool]
                self.assertEqual(row["status"], reference["artifact"]["status"])
                if row["status"] == "refused":
                    self.assertEqual(set(row), {"status"})
                    continue
                self.assertEqual(row["epub_sha256"], reference["artifact"]["epub_sha256"])
                self.assertEqual(row["text"], reference["text"])
                self.assertEqual(row["screen_fit"], reference["screen_fit"])
                self.assertEqual(row["flow"]["expected"], reference["flow"]["expected"])
                for category in row["rasters"]["categories"].values():
                    self.assertEqual(sum(category["raster_match"].values()), category["reviewed_crops"])
                    self.assertLessEqual(category["reviewed_crops"], category["obligations"])
                for kind in ("tables", "figures"):
                    self.check_counts(row["objects"][kind])
                for version, sample in row.get("inline_math", {}).items():
                    for values in sample.values():
                        self.check_counts(values)
                        if version == "after":
                            self.check_formula_audit(values)
                    self.assertEqual(sum(v["obligations"] for v in sample.values()),
                                     result["math_controls"][doc]["intact"]["expected"])
        self.assertEqual(result["math_controls"].keys(), result["math_mutations"].keys())
        for doc, controls in result["math_controls"].items():
            mutations = result["math_mutations"][doc]
            self.assertEqual(set(mutations), {"script_role", "operator", "fraction_order"})
            for trial in mutations.values():
                changed, untouched = trial["changed"], trial["unchanged"]
                self.assertEqual(changed["expected"] + untouched["expected"], controls["intact"]["expected"])
                self.assertEqual(changed["expected"], changed["failed"])
                self.assertEqual(untouched["expected"], untouched["passed"])
                for bucket in (changed, untouched):
                    self.assertEqual(bucket["expected"], bucket["passed"] + bucket["failed"] + bucket["unassessed"])
            self.assertEqual(controls["intact"]["passed"], controls["intact"]["expected"])
            self.assertEqual(controls["substituted"]["failed"], controls["substituted"]["expected"])
            self.assertEqual(controls["intact"]["failed"], 0)
            self.assertEqual(controls["substituted"]["passed"], 0)
            for case in controls.values():
                self.assertEqual(case["expected"], case["passed"] + case["failed"] + case["unassessed"])
                self.check_counts(case["tables"])

    def check_counts(self, values):
        for axis in values["dimensions"].values():
            self.assertEqual(axis["denominator"], axis["pass"] + axis["fail"])
            self.assertEqual(values["obligations"],
                             axis["denominator"] + axis["unassessed"] + axis["not_applicable"])

    def check_formula_audit(self, values):
        observed = {axis: Counter() for axis in (*pilot.MATH_AXES, "joint")}
        identifiers = []
        for key, formulas in values["formula_ids_by_verdict"].items():
            verdicts = dict(part.split("=") for part in key.split(", "))
            self.assertEqual(tuple(verdicts), pilot.MATH_AXES)
            self.assertTrue(formulas)
            self.assertEqual(formulas, sorted(formulas))
            identifiers.extend(formulas)
            for axis, verdict in verdicts.items():
                observed[axis][verdict] += len(formulas)
            verdict = pilot.joint_math_verdict({
                axis: {"pass": True, "fail": False}.get(value) for axis, value in verdicts.items()
            })
            observed["joint"][pilot.layer_objects.OUTCOMES[verdict]] += len(formulas)
        self.assertEqual(len(set(identifiers)), len(identifiers))
        self.assertEqual(len(identifiers), values["obligations"])
        for axis, counts in observed.items():
            expected = values["dimensions"][axis]
            self.assertTrue(counts.keys() <= expected.keys() - {"denominator"})
            for verdict in ("pass", "fail", "unassessed", "not_applicable"):
                self.assertEqual(counts[verdict], expected[verdict])
