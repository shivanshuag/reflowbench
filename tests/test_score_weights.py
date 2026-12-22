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


def reports_with_unavailable(status="refused"):
    paired, archive, pins = reports()
    paired["common"]["ids"] = archive["common_scored"]["ids"] = ["short", "empty"]
    _, long, empty = archive["documents"]
    long["reference"]["inline_math"] = 4
    empty["reference"] = {"prose": 2, "inline_math": 1}
    for tool, row in empty["tools"].items():
        scores = {metric: counts(0, 0, 1 if metric != "prose" else 2) for metric in METRICS}
        row["scores"] = {**scores, "flow": counts(0, 0, 2)}
        paired["documents"]["empty"][tool].update(before=scores, after=scores)

    calibre = paired["documents"]["long"]["calibre"]
    for metric in METRICS:
        if metric != "prose":
            strict = counts(1, 1, 2)
            long["tools"]["calibre"]["scores"][metric] = calibre["before"][metric] = strict
            calibre["after"][metric] = counts(2, 1, 1)
    artifact = {"status": status}
    long["tools"]["vermicell"] = {"artifact": artifact}
    vermicell = paired["documents"]["long"]["vermicell"]
    zeros = dict.fromkeys(METRICS, counts(0, 0, 0))
    vermicell.update(status=status, artifact=artifact, before=zeros, after=zeros,
                     unavailable={metric: 10 if metric == "prose" else 4 for metric in METRICS})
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

    def test_all_attempts_count_unavailable_separately_from_empty_output(self):
        for status in ("refused", "error", "timeout"):
            with self.subTest(status=status):
                result = compare(*reports_with_unavailable(status))
                self.assertEqual(result["common"]["n"], 2)
                self.assertEqual(result["all_attempts"]["n"], 3)
                for axis, stages in result["all_attempts"]["axes"].items():
                    is_math = axis.startswith("inline_math_")
                    withheld = 4 if is_math else 10
                    for stage in stages.values():
                        self.assertEqual((stage["n"], stage["eligible_passages"]), (2, 5) if is_math else (3, 13))
                        tool = stage["tools"]["vermicell"]
                        self.assertEqual(tool["counts"]["unavailable"], withheld)
                        expected_reasons = dict.fromkeys(("refused", "error", "timeout"), 0)
                        expected_reasons[status] = withheld
                        self.assertEqual(tool["unavailable_by_status"], expected_reasons)
                        self.assertEqual(tool["counts"]["unknown"], {"prose": 3, "flow": 2}.get(axis, 1))
                        self.assertEqual(tool["equal_document_pass_rate"], 0)
                        self.assertEqual(tool["pooled_pass_rate"], 0)
                prose = result["all_attempts"]["axes"]["prose"]["after"]["tools"]["calibre"]
                self.assertEqual(prose["counts"], {"passed": 2, "failed": 0, "unknown": 11, "unavailable": 0})
                self.assertAlmostEqual(prose["equal_document_pass_rate"], 1.1 / 3)
                self.assertEqual(prose["pooled_pass_rate"], 2 / 13)

    def test_converter_label_swap_only_swaps_results(self):
        paired, archive, pins = reports_with_unavailable()
        original = compare(paired, archive, pins)
        swap = {"calibre": "vermicell", "vermicell": "calibre"}

        def relabel(mapping):
            return {swap[key]: value for key, value in mapping.items()}

        archive["tools"] = relabel(archive["tools"])
        for document in archive["documents"]:
            document["tools"] = relabel(document["tools"])
        paired["documents"] = {key: relabel(value) for key, value in paired["documents"].items()}
        expected = deepcopy(original)
        for axes in (expected["axes"], expected["all_attempts"]["axes"]):
            for axis in axes.values():
                for stage in axis.values():
                    stage["tools"] = relabel(stage["tools"])
        self.assertEqual(compare(paired, archive, pins), expected)

    def test_rejects_inconsistent_unavailable_counts(self):
        paired, archive, pins = reports_with_unavailable()
        paired["documents"]["long"]["vermicell"]["unavailable"]["inline_math_joint"] = 0
        with self.assertRaisesRegex(ValueError, "Unexpected unavailable passages"):
            compare(paired, archive, pins)
