from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.dense_math import (
    AXES,
    compare,
    merge_verdicts,
    public_groups,
    run,
    summarize,
    transitions,
    validate_baseline,
)
from scripts.calibration_controls import MATH_AXES

DOCS = Path(__file__).resolve().parents[1] / "docs"
OUTCOMES = {None: "unknown", True: "passed", False: "failed"}


def verdict(placement=None, coverage=None, structure=None):
    return dict(zip(MATH_AXES, (placement, coverage, structure), strict=True))


class DenseReplayTest(unittest.TestCase):
    def test_published_report_hash_is_required_before_reading_inputs(self):
        published = DOCS / "math-windows20.json"
        with TemporaryDirectory() as directory:
            alternate = Path(directory) / "windows.json"
            alternate.write_bytes(published.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "Published math windows SHA-256 differs"):
                run(SimpleNamespace(windows=alternate))

    def test_original_and_published_baselines_must_replay(self):
        original = {"slot-1": verdict(), "slot-2": verdict(True, False, None)}
        baseline = {"slot-1": verdict(True, True, True), "slot-2": original["slot-2"]}
        published = transitions(compare(original, baseline, original.keys()))
        frozen = {
            f"inline_math_{axis}": dict(expected=2, passed=0, failed=0, unknown=2)
            for axis in AXES
        }
        for axis, outcome in (("placement", "passed"), ("coverage", "failed"), ("joint", "failed")):
            frozen[f"inline_math_{axis}"][outcome] += 1
            frozen[f"inline_math_{axis}"]["unknown"] -= 1
        changes = validate_baseline(original, baseline, original.keys(), published, frozen, "test")
        self.assertEqual(set(changes), {"slot-1"})
        self.assertIs(changes["slot-1"]["after"]["joint"], True)
        with self.assertRaisesRegex(ValueError, "Published math-window transitions differ"):
            validate_baseline(original, original, original.keys(), published, frozen, "test")
        frozen["inline_math_joint"]["failed"] = 0
        with self.assertRaisesRegex(ValueError, "Original frozen math scores differ"):
            validate_baseline(original, baseline, original.keys(), published, frozen, "test")

    def test_partial_observations_preserve_resolved_axes_and_inventory(self):
        before = {"a": verdict(True), "b": verdict(), "c": verdict(True, False, True)}
        additions = {"a": verdict(coverage=True, structure=True)}
        merged = merge_verdicts(before, additions)
        slots = compare(before, merged, before.keys())
        groups = public_groups(
            [{"anchor_id": "p", "slot_ids": ["a", "b"], "status": "ambiguous_split",
              "resolved_slot_ids": ["a"],
              "observed": "restricted fixture input"}],
            {"a": "p", "b": "p", "c": "p"}, slots,
        )
        self.assertEqual(groups, [{"anchor_id": "p", "slot_ids": ["a", "b"],
                                   "status": "ambiguous_split", "resolved_slot_ids": ["a"]}])
        report = summarize([{"expected": 3, "transitions": transitions(slots), "groups": groups}])
        self.assertEqual(report["expected"], 3)
        self.assertEqual(report["transitions"]["joint"], {
            "unknown_to_passed": 1, "unknown_to_unknown": 1, "failed_to_failed": 1,
        })
        self.assertEqual(report["remaining_unknown"], dict.fromkeys(AXES, 1))
        self.assertEqual(report["groups"], {"ambiguous_split": 1})

        for invalid in ({"a": verdict(False)}, {"c": verdict(coverage=True)},
                        {"missing": verdict(True)}, {"a": verdict(1)}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                merge_verdicts(before, invalid)

    def test_invalid_group_membership_is_rejected(self):
        anchors = {"a": "p", "b": "q", "c": "p"}
        for slots in (["a", "b"], ["a", "a"], ["a", "unreviewed"]):
            with self.subTest(slots=slots), self.assertRaisesRegex(ValueError, "Invalid dense math group"):
                public_groups([{"anchor_id": "p", "slot_ids": slots, "status": "ambiguous_split"}],
                              anchors, {})

    def test_published_dense_report_accounts_for_every_frozen_slot(self):
        baseline_bytes = (DOCS / "math-windows20.json").read_bytes()
        baseline = json.loads(baseline_bytes)
        report = json.loads((DOCS / "dense-math20.json").read_bytes())
        self.assertIs(report["official"], False)
        self.assertEqual(report["math_windows_report_sha256"], sha256(baseline_bytes).hexdigest())
        self.assertEqual(report["frozen_results_sha256"], baseline["results_sha256"])
        frozen = json.loads((DOCS / "prospective20.json").read_bytes())
        frozen_documents = {row["id"]: row for row in frozen["documents"]}
        self.assertEqual(report["tools"].keys(), baseline["tools"].keys())
        for tool, baseline_tool in baseline["tools"].items():
            total = {axis: Counter() for axis in AXES}
            group_counts = Counter()
            inventory = 0
            self.assertEqual(report["documents"].keys(), baseline_tool["documents"].keys())
            for identifier, document in report["documents"].items():
                observed = document["tools"][tool]
                groups, slots = observed["groups"], observed["slots"]
                frozen_document = frozen_documents[identifier]
                self.assertEqual(document["reference"], frozen_document["reference"])
                self.assertEqual(observed["epub_sha256"],
                                 frozen_document["tools"][tool]["artifact"]["epub_sha256"])
                self.assertEqual(len(slots), document["expected"])
                self.assertEqual(len(slots), observed["expected"])
                inventory += len(slots)
                resolved = set()
                for group in groups:
                    self.assertEqual(group.keys(), {"anchor_id", "slot_ids", "status", "resolved_slot_ids"})
                    self.assertLessEqual(set(group["slot_ids"]), slots.keys())
                    self.assertLessEqual(set(group["resolved_slot_ids"]), set(group["slot_ids"]))
                    resolved.update(group["resolved_slot_ids"])
                    group_counts[group["status"]] += 1
                self.assertEqual(resolved, {slot for slot, row in slots.items()
                                            if row["before"]["joint"] is None
                                            and row["after"]["joint"] is not None})
                for row in slots.values():
                    for verdicts in row.values():
                        axes = {verdicts[axis] for axis in MATH_AXES}
                        joint = False if False in axes else True if axes == {True} else None
                        self.assertIs(verdicts["joint"], joint)
                for axis in AXES:
                    expected_before = Counter()
                    for pair, count in baseline_tool["documents"][identifier][axis].items():
                        expected_before[pair.rsplit("_to_", 1)[1]] += count
                    prior = Counter()
                    pairs = Counter()
                    for slot, row in slots.items():
                        before, after = row["before"][axis], row["after"][axis]
                        self.assertIn(type(after), (type(None), bool))
                        if before is not None:
                            self.assertIs(before, after, (tool, identifier, slot, axis))
                        prior[OUTCOMES[before]] += 1
                        pairs[f"{OUTCOMES[before]}_to_{OUTCOMES[after]}"] += 1
                    self.assertEqual(prior, expected_before)
                    self.assertEqual(pairs, observed["transitions"][axis])
                    total[axis].update(pairs)
                for slot, row in baseline_tool["changed_slots"].get(identifier, {}).items():
                    self.assertEqual(slots[slot]["before"], row["after"])
            summary = report["tools"][tool]
            self.assertEqual(inventory, 78)
            self.assertEqual(inventory, summary["expected"])
            self.assertEqual(total, summary["transitions"])
            self.assertEqual(group_counts, summary["groups"])
            for axis in AXES:
                self.assertEqual(summary["remaining_unknown"][axis],
                                 total[axis]["unknown_to_unknown"])

    def test_published_calibration_windows_and_dense_transitions_reconcile(self):
        baseline_bytes = (DOCS / "calibration5.json").read_bytes()
        frozen = json.loads(baseline_bytes)
        report = json.loads((DOCS / "dense-calibration5.json").read_bytes())
        self.assertIs(report["official"], False)
        self.assertEqual(report["calibration_sha256"], sha256(baseline_bytes).hexdigest())
        original = frozen["documents"][report["document_id"]]
        self.assertEqual(report["tools"].keys(), original.keys())
        states = {"pass": "passed", "fail": "failed", "unassessed": "unknown"}
        for tool, record in report["tools"].items():
            reference = original[tool]
            self.assertEqual(record["epub_sha256"], reference["epub_sha256"])
            self.assertEqual(record["windows_vs_calibration"]["expected"], 218)
            self.assertEqual(record["dense_vs_windows"]["expected"], 218)
            for axis in AXES:
                prior = {}
                for source, state in states.items():
                    prior[state] = sum(section["dimensions"][axis][source]
                                       for section in reference["inline_math"]["after"].values())
                for step in ("windows_vs_calibration", "dense_vs_windows"):
                    evidence = record[step]
                    counts_before, counts_after = Counter(), Counter()
                    for pair, count in evidence["transitions"][axis].items():
                        before, after = pair.split("_to_")
                        self.assertTrue(before == "unknown" or before == after)
                        counts_before[before] += count
                        counts_after[after] += count
                    self.assertEqual(sum(counts_after.values()), 218)
                    self.assertEqual(counts_before, {key: value for key, value in prior.items() if value})
                    self.assertEqual(counts_after["unknown"], evidence["remaining_unknown"][axis])
                    prior = counts_after


if __name__ == "__main__":
    unittest.main()
