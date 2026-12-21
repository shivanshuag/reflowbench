import unittest

from reflowbench.raster_cohort import ABSENCE_CHECKS, findings


class RasterCohortTests(unittest.TestCase):
    def setUp(self):
        self.units = [
            {"id": "text", "text": "Repeated label"},
            {"id": "pixels", "text": "Photographed label"},
            {"id": "missing", "text": "Distinct omitted phrase"},
        ]
        self.spine = {"page.xhtml": "chapter-hash"}
        self.images = {"picture.png": "image-hash"}
        self.text = "Repeated label Repeated label"
        self.full = {"id": "pixels", "status": "raster_full",
                     "image": "picture.png", "image_sha256": "image-hash"}

    def score(self, decisions=()):
        return findings(self.units, ["text", "pixels", "missing"],
                        self.text, self.spine, self.images, decisions)

    def test_selectable_overlap_and_raster_only_are_separate(self):
        result = self.score([self.full, self.full | {"id": "text"}])
        self.assertEqual(result["unassigned_exact_occurrences"], {"text": [[0, 14], [15, 29]]})
        self.assertEqual(result["raster_full"], 2)
        self.assertEqual(result["visible_only_witness"], 1)
        self.assertEqual(result["unresolved"], 1)
        self.assertEqual(result["reviewed_absent"], 0)

    def test_missing_alignment_and_token_evidence_never_prove_absence(self):
        result = self.score()
        self.assertEqual(result["unresolved"], 2)
        self.assertEqual(result["reviewed_absent"], 0)
        self.assertEqual(self.score([self.full | {"status": "raster_partial"}])["visible_only_witness"], 0)

    def test_raster_locator_digest_and_unique_ids(self):
        for row in (self.full | {"image": "detached.png"}, self.full | {"image_sha256": "changed"}):
            with self.assertRaisesRegex(ValueError, "Raster locator"):
                self.score([row])
        with self.assertRaisesRegex(ValueError, "unique unresolved"):
            self.score([self.full, self.full])

    def test_attestation_requires_complete_scope_and_rejects_contradictions(self):
        row = {"id": "missing", "status": "reviewed_absent", "checks": ABSENCE_CHECKS,
               "spine_sha256": self.spine, "raster_sha256": self.images}
        self.assertEqual(self.score([row])["reviewed_absent"], 1)
        for damaged in (row | {"checks": ABSENCE_CHECKS[:-1]}, row | {"spine_sha256": {}},
                        row | {"raster_sha256": {}}):
            with self.assertRaisesRegex(ValueError, "Absence"):
                self.score([damaged])
        with self.assertRaisesRegex(ValueError, "contradicts"):
            self.score([row | {"id": "text"}])
        self.text += " phrase omitted Distinct"
        with self.assertRaisesRegex(ValueError, "contradicts"):
            self.score([row])
