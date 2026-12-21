import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.semantic_pilot import aggregate, bind_output, checked_json, review_counts, summarize
from scripts.reviewed_comparison import digest


class SemanticPilotTests(unittest.TestCase):
    def test_aggregate_pools_denominators(self):
        rows = [
            {"matched": 1, "expected": 1, "recall": 1.0, "actual": 2, "precision": 0.5},
            {"matched": 0, "expected": 3, "recall": 0.0, "actual": 0, "precision": None},
        ]
        self.assertEqual(aggregate(rows), {
            "matched": 1, "expected": 4, "recall": 0.25, "actual": 2, "precision": 0.5,
        })
        rows = [
            dict(matched=1, comparable=1, eligible=3, reference_edges=4, accuracy=1, coverage=1/3),
            dict(matched=0, comparable=0, eligible=1, reference_edges=2, accuracy=None, coverage=0),
        ]
        self.assertEqual(aggregate(rows), dict(matched=1, comparable=1, eligible=4,
                                              reference_edges=6, accuracy=1, coverage=0.25))

    def test_checked_json_uses_external_pin(self):
        with TemporaryDirectory() as directory:
            manifest = Path(directory) / "freeze.json"
            manifest.write_bytes(b"{}")
            self.assertEqual(checked_json(manifest, digest(b"{}"), "Freeze"), {})
            with self.assertRaisesRegex(ValueError, "Freeze SHA-256 differs"):
                checked_json(manifest, digest(b"[]"), "Freeze")

    def test_binding_rejects_other_converter_artifact(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory) / "vermicell"
            folder.mkdir()
            epub = folder / "guide.epub"
            epub.write_bytes(b"another converter")
            with self.assertRaisesRegex(ValueError, "Matrix artifact pin differs"):
                bind_output(folder, "guide", {"status": "returned", "epub_sha256": digest(b"pinned")})

    def test_refusal_without_epub(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            payload = json.dumps({"id": "guide", "refused": True, "reason": "private"}).encode()
            (folder / "guide.refusal.json").write_bytes(payload)
            expected = {"status": "refused", "refusal_sha256": digest(payload)}
            self.assertEqual(bind_output(folder, "guide", expected), (None, expected))

    def test_review_counts_retain_unresolved_dispositions(self):
        decisions = {
            "items": {"one": {"status": "rejected"}, "two": {"status": "accepted"}},
            "author_only": {"three": {"status": "deferred"}},
            "uncertainties": {"author:0": {"status": "resolved"}},
            "changes": {"node:one": {"reason": "private"}},
        }
        self.assertEqual(review_counts(decisions), {
            "items": {"accepted": 1, "rejected": 1, "deferred": 0},
            "author_only": {"confirmed": 0, "deferred": 1},
            "uncertainties": {"resolved": 1, "deferred": 0},
            "changes": 1,
        })


    def test_refusals_and_deferred_references_stay_outside_score_denominators(self):
        cases = [
            {"artifact": {"status": "refused"}, "score_status": "refused"},
            {"artifact": {"status": "returned"}, "score_status": "unresolved_reference"},
            {"artifact": {"status": "returned"}, "score_status": "exploratory",
             "exploratory_metrics": {"notes": {"matched": 1, "expected": 2, "recall": 0.5}}},
            {"artifact": {"status": "returned"}, "score_status": "scored",
             "metrics": {"notes": {"matched": 3, "expected": 4, "recall": 0.75}}},
        ]
        result = summarize([{"tools": {"vermicell": tool}} for tool in cases], "vermicell")
        self.assertEqual(result["statuses"], {"returned": 3, "empty": 0, "refused": 1})
        self.assertEqual(result["score_statuses"],
                         {"refused": 1, "unresolved_reference": 1, "exploratory": 1, "scored": 1})
        self.assertEqual(result["scored_documents"], 1)
        self.assertEqual(result["metrics"], cases[3]["metrics"])
