import unittest

from scripts.effective_pilot import (
    TOOLS, changed_metrics, common_aligned, compatible_visual_rows, effective_state,
)


class EffectivePilotTest(unittest.TestCase):
    def test_visual_review_requires_unchanged_object_and_caption(self):
        node = {"id": "figure", "kind": "figure", "page": 1, "source_ids": ["f1"],
                "captions": ["caption"], "bbox": [0, 0, 1, 1]}
        caption = {"id": "caption", "kind": "caption", "text": "A caption"}
        reviews = {("figure", "f1", 1): [{"visual": True}]}
        baseline = {"nodes": [node, caption]}
        effective = {"nodes": [{**node, "element_review": {"status": "accepted"}}, caption]}
        self.assertEqual(compatible_visual_rows(reviews, baseline, effective), reviews)
        effective["nodes"][1] = {**caption, "text": "Corrected caption"}
        self.assertEqual(compatible_visual_rows(reviews, baseline, effective), {})
        effective["nodes"] = [{**node, "equivalent": "new equivalent"}, caption]
        self.assertEqual(compatible_visual_rows(reviews, baseline, effective), {})

    def test_resolving_uncertainties_preserves_other_semantic_deferrals(self):
        pins = {"resolved": False, "deferred": {"uncertainties": 1, "reviewer_items": 1}}
        review = {"inherited_semantic_deferrals": {"final:0": "resolved_in_effective_overlay"}}
        self.assertEqual(effective_state(pins, review), {
            "resolved": False, "deferred": {"uncertainties": 0, "reviewer_items": 1},
        })
        self.assertTrue(effective_state({"deferred": {"uncertainties": 1}}, review)["resolved"])

    def test_delta_reports_changed_leaf_fields(self):
        baseline = {"math": {"passed": 0, "unassessed": 2}, "text": {"matched": 10}}
        effective = {"math": {"passed": 1, "unassessed": 1}, "text": {"matched": 10}}
        self.assertEqual(list(changed_metrics(baseline, effective)), ["math.passed", "math.unassessed"])

    def test_common_alignment_counts_exclude_refused_documents(self):
        counts = {"reference_units": 2, "reference_chars": 20, "matched_units": 1,
                  "matched_chars": 18, "matched_edits": 1, "unresolved_units": 1}
        reference = {"content": {"aligned": counts}}
        returned = {tool: {"base": reference, "effective": reference} for tool in TOOLS}
        rejected = {**returned, "vermicell": {"artifact": {"status": "refused"}}}
        report = common_aligned({"included": {"tools": returned}, "excluded": {"tools": rejected}})
        self.assertEqual(report["document_count"], 1)
        self.assertEqual(report["tools"]["calibre"]["effective"], counts)
