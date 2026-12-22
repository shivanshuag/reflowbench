"""The public policy and results must describe the same reviewed references."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.semantic_reference import ReferenceError
from scripts.placement_pilot import load_policy


DOCS = Path(__file__).resolve().parents[1] / "docs"


class PlacementPilotTest(unittest.TestCase):
    def test_reference_revision_or_cohort_drift_rejected(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "rules.json"
            path.write_text(json.dumps({"version": 1, "documents": {"book": {
                "effective_sha256": "old", "review": "Reviewed.", "groups": [],
            }}}))
            for hashes in ({"book": "new"}, {"other": "old"}, {}):
                with self.subTest(hashes=hashes), self.assertRaises(ReferenceError):
                    load_policy(path, hashes)

    def test_published_placement_coverage(self):
        result = json.loads((DOCS / "placement5.json").read_bytes())
        baseline = json.loads((DOCS / "reading5.json").read_bytes())
        rules_path = DOCS / "placement-rules5.json"
        rows = json.loads(rules_path.read_bytes())["documents"]
        rules, digest = load_policy(rules_path, {doc: row["effective_sha256"] for doc, row in rows.items()})
        self.assertEqual(digest, result["placement_review_sha256"])
        self.assertEqual(rules.keys(), baseline["documents"].keys())
        self.assertEqual(result["documents"].keys(), rules.keys())
        counts = Counter()
        for doc, groups in rules.items():
            controls = result["controls"][doc]
            counts.update(controls)
            self.assertGreater(controls["body_reversals"], 0)
            self.assertGreater(controls["body_deletions"], 0)
            self.assertEqual(controls["alternatives"], sum(len(g["alternatives"]) for g in groups))
            self.assertEqual(controls["deletions"], controls["alternatives"])
            self.assertEqual(controls["dislocations"], len(groups))
            old = baseline["documents"][doc]
            self.assertEqual(result["documents"][doc].keys(), old.keys())
            for tool, score in result["documents"][doc].items():
                self.assertEqual(score["status"], old[tool]["artifact"]["status"])
                if score["status"] == "refused":
                    continue
                self.assertEqual(score["original_flow"], old[tool]["flow"])
                self.assertEqual(score["selectable_text"], old[tool]["text"])
                self.assertEqual(len(score["placement_order"]["rules"]), len(groups))
        self.assertGreater(counts["shared_slots"], 0)
        self.assertGreater(counts["stationary_reversals"], 0)
