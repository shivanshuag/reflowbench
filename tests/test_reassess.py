from hashlib import sha256
from unittest import TestCase

from scripts.reassess import select_changes, transitions


class ReassessTests(TestCase):
    def test_sample_ranks_across_tools_and_cohorts_and_excludes_prior_review(self):
        def change(tool, document, cohort, *, axis="prose", before="unknown", after="passed"):
            return {"axis": axis, "tool": tool, "document_id": document, "obligation_id": "p-1",
                    "cohort": cohort, "before": before, "after": after}

        prior = change("vermicell", "reviewed", "fresh25")
        novel = [change("pymupdf", "first", "prospective20"), change("calibre", "second", "fresh25")]
        separate = change("vermicell", "third", "fresh25", axis="inline_math", after="failed")

        def rank(row):
            key = "rb52|{axis}|{tool}|{document_id}|{obligation_id}".format(**row)
            return sha256(key.encode("utf-8")).hexdigest()

        expected = min(novel, key=rank)
        selected = select_changes([prior, separate, *novel], [prior])
        self.assertEqual(selected, [{**separate, "sha256": rank(separate)}, {**expected, "sha256": rank(expected)}])
        self.assertEqual(selected, select_changes([*reversed(novel), separate, prior], [prior]))

    def test_transitions_require_complete_inventory_and_preserve_passes(self):
        before = {"p1": "passed", "p2": "unknown"}
        self.assertEqual(transitions(before, {"p1": "passed", "p2": "failed"}, verdict=str),
                         {"p1": ("passed", "passed"), "p2": ("unknown", "failed")})
        with self.assertRaisesRegex(ValueError, "inventory"):
            transitions(before, {"p1": "passed"}, verdict=str)
        with self.assertRaisesRegex(ValueError, "removed"):
            transitions(before, {"p1": "failed", "p2": "unknown"}, verdict=str)
