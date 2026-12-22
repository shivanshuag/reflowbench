from copy import deepcopy
from unittest import TestCase

from scripts.score_weights import METRICS, compare


def counts(passed, failed, unknown):
    return {"expected": passed + failed + unknown, "passed": passed, "failed": failed, "unknown": unknown}


def reports():
    ids = ["short", "long", "empty"]
    tools = ("calibre", "vermicell")
    pins = {"archive": "a" * 64, "paired": "b" * 64}
    selection = "c" * 64
    lock = "d" * 64
    paired = {
        "version": 1, "cohort": "synthetic", "common": {"ids": ids}, "documents": {},
        "input_sha256": {"archive": pins["archive"], "selection": selection, "lock": lock},
    }
    archive = {
        "version": 1, "common_scored": {"ids": ids}, "documents": [],
        "tools": dict.fromkeys(tools), "selection_sha256": selection, "reference_lock_sha256": lock,
    }
    for identifier, prose in zip(ids, (1, 10, 0)):
        document = {"id": identifier, "reference": {"prose": prose, "inline_math": 0}, "tools": {}}
        archive["documents"].append(document)
        paired["documents"][identifier] = {}
        for tool in tools:
            passed = {"calibre": {"short": 1}, "vermicell": {"long": 8}}[tool].get(identifier, 0)
            status = "empty" if identifier == "empty" else "returned"
            artifact = {"status": status, "epub_sha256": "1" * 64}
            baseline = {metric: counts(0, 0, 0) for metric in METRICS}
            baseline["prose"] = counts(passed, 0, prose - passed)
            after = deepcopy(baseline)
            if identifier == "long" and tool == "calibre":
                after["prose"] = counts(1, 0, 9)
            document["tools"][tool] = {
                "artifact": artifact, "scores": {**baseline, "flow": counts(0, prose, 0)},
            }
            paired["documents"][identifier][tool] = {
                "status": status, "artifact": artifact, "before": deepcopy(baseline), "after": after,
                "unavailable": dict.fromkeys(METRICS, 0),
            }
    return paired, archive, pins


class ScoreWeightsTests(TestCase):
    def test_unknown_counts_and_zero_eligible_documents(self):
        result = compare(*reports())
        self.assertEqual(result["common"]["n"], 3)
        prose = result["axes"]["prose"]
        before = prose["before"]
        self.assertEqual((before["n"], before["eligible_passages"]), (2, 11))
        calibre = before["tools"]["calibre"]
        vermicell = before["tools"]["vermicell"]
        self.assertEqual(calibre["counts"], {"passed": 1, "failed": 0, "unknown": 10})
        self.assertEqual(calibre["equal_document_pass_rate"], 0.5)
        self.assertEqual(vermicell["equal_document_pass_rate"], 0.4)
        self.assertEqual(calibre["pooled_pass_rate"], 1 / 11)
        self.assertEqual(vermicell["pooled_pass_rate"], 8 / 11)
        self.assertEqual(prose["after"]["tools"]["calibre"]["pooled_pass_rate"], 2 / 11)
        flow = result["axes"]["flow"]["strict"]["tools"]["calibre"]
        self.assertEqual(flow["counts"], {"passed": 0, "failed": 11, "unknown": 0})
        none = result["axes"]["inline_math_joint"]["after"]
        self.assertEqual((none["n"], none["eligible_passages"]), (0, 0))
        self.assertIsNone(none["tools"]["calibre"]["pooled_pass_rate"])
        self.assertIsNone(none["tools"]["calibre"]["equal_document_pass_rate"])

    def test_rejects_binding_and_artifact_mismatches(self):
        paired, archive, pins = reports()
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            compare(paired, archive, {**pins, "archive": "e" * 64})
        paired["documents"]["short"]["calibre"]["artifact"] = {"status": "returned"}
        with self.assertRaisesRegex(ValueError, "Artifact binding"):
            compare(paired, archive, pins)

    def test_rejects_mismatched_common_set_and_inconsistent_counts(self):
        paired, archive, pins = reports()
        paired["common"]["ids"] = ["short", "long", "long"]
        with self.assertRaisesRegex(ValueError, "Common scored"):
            compare(paired, archive, pins)
        paired, archive, pins = reports()
        paired["documents"]["short"]["calibre"]["after"]["prose"]["unknown"] = 1
        with self.assertRaisesRegex(ValueError, "Invalid denominator or verdict counts"):
            compare(paired, archive, pins)
        paired, archive, pins = reports()
        paired["documents"]["short"]["calibre"]["before"]["prose"] = counts(0, 0, 1)
        with self.assertRaisesRegex(ValueError, "Paired baseline differs"):
            compare(paired, archive, pins)
