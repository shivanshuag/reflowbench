import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from reflowbench.object_fidelity import (
    aggregate_object_fidelity,
    compare_object_fidelity,
    score_object_fidelity,
)


from scripts.object_pilot import run


class ObjectFidelityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.pdf = self.root / "source.pdf"
        self.pdf.write_bytes(b"frozen PDF")
        self.epub = self.root / "output.epub"
        self.epub.write_bytes(b"conversion")
        self.evidence = self.root / "evidence.json"
        self.write_evidence({"pdf": {"sha256": self.digest(self.pdf)}})
        self.review = self.root / "review.json"

    @staticmethod
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def write_evidence(self, source):
        self.evidence.write_text(json.dumps({
            "source": source,
            "visual_obligations": [
                {"id": "repeated", "kind": "table-wrap"},
                {"id": "repeated", "kind": "fig"},
                {"kind": "table"},
                {"kind": "figure"},
                {"obligation": "Private source excerpt"},
            ],
        }))

    def write_review(self, *rows, **overrides):
        self.review.write_text(json.dumps({
            "pdf_sha256": self.digest(self.pdf),
            "evidence_sha256": self.digest(self.evidence),
            "epub_sha256": self.digest(self.epub),
            "reviewer_type": "model",
            "assessments": rows,
        } | overrides))

    def score(self):
        return score_object_fidelity(self.pdf, self.evidence, self.epub, self.review)

    def test_dimensions_counts_and_privacy(self):
        self.write_review(
            {"obligation_index": 0, "status": "reviewed", "evidence": "Private locator",
             "coverage": True, "cell_content": False, "relationships": None,
             "native_markup": "not_applicable", "visual_legibility": True,
             "rendered_review": True},
            {"obligation_index": 1, "status": "reviewed", "evidence": "Package markup",
             "coverage": True, "association": True, "accessible_equivalent": False},
            {"obligation_index": 2, "status": "refused", "evidence": "Cannot assess"},
        )
        result = self.score()
        table = result["categories"]["table"]
        self.assertEqual(table["obligations"], 2)
        self.assertEqual(table["reviews"], {"human": 0, "model": 1, "missing": 0, "refused": 1})
        self.assertEqual(table["dimensions"]["cell_content"]["fail"], 1)
        self.assertEqual(table["dimensions"]["relationships"]["unassessed"], 2)
        self.assertEqual(table["dimensions"]["native_markup"]["not_applicable"], 1)
        self.assertEqual(table["dimensions"]["visual_legibility"]["pass"], 1)
        self.assertEqual(table["review_modes"]["rendered"], 1)
        figure = result["categories"]["figure"]
        self.assertEqual(figure["reviews"]["missing"], 1)
        self.assertEqual(figure["review_modes"]["non_rendered"], 1)
        self.assertEqual(figure["dimensions"]["visual_fidelity"]["unassessed"], 2)
        self.assertEqual(result["categories"]["other"]["obligations"], 1)
        self.assertNotIn("Private", json.dumps(result))

    def test_pin_mismatches(self):
        for name in ("pdf_sha256", "evidence_sha256", "epub_sha256"):
            with self.subTest(name=name):
                self.write_review(**{name: "incorrect"})
                with self.assertRaisesRegex(ValueError, name):
                    self.score()
        self.write_evidence({"sha256": "incorrect"})
        self.write_review()
        with self.assertRaisesRegex(ValueError, "Frozen evidence PDF pin"):
            self.score()

    def test_invalid_rows(self):
        row = {"obligation_index": 0, "status": "reviewed", "evidence": "Table markup"}
        for rows in (
            (row, row),
            (row | {"obligation_index": True},),
            (row | {"obligation_index": 5},),
            (row | {"coverage": 1},),
            (row | {"status": "refused", "coverage": False},),
            (row | {"visual_legibility": False},),
            (row | {"evidence": ""},),
            (row | {"visual_fidelity": True, "rendered_review": True},),
        ):
            with self.subTest(rows=rows):
                self.write_review(*rows)
                with self.assertRaises(ValueError):
                    self.score()

    def test_pair_missing_epub_and_aggregate(self):
        self.write_evidence({"sha256": self.digest(self.pdf)})
        self.write_review(reviewer_type="human")
        result = compare_object_fidelity(
            self.pdf, self.evidence, None, self.epub, candidate_review=self.review,
        )
        reference = result["reference"]
        self.assertIsNone(reference["epub_sha256"])
        self.assertIsNone(reference["review_sha256"])
        self.assertEqual(reference["categories"]["table"]["reviews"]["missing"], 2)
        self.assertEqual(result["candidate"]["reviewer_type"], "human")
        self.assertEqual(aggregate_object_fidelity([reference])["categories"], reference["categories"])
        with self.assertRaisesRegex(ValueError, "Duplicate evidence"):
            aggregate_object_fidelity(result.values())

    def test_pilot_validates_native_refusal_and_requires_every_row(self):
        identifier = "doc"
        ids = self.root / "ids"
        ids.write_text(identifier)
        (self.root / "doc.pdf").write_bytes(self.pdf.read_bytes())
        (self.root / "packs/doc").mkdir(parents=True)
        (self.root / "packs/doc/evidence.json").write_bytes(self.evidence.read_bytes())
        for side in ("calibre", "vermicell"):
            (self.root / side).mkdir()
            (self.root / "objects" / side).mkdir(parents=True)
        (self.root / "calibre/doc.epub").write_bytes(self.epub.read_bytes())
        (self.root / "vermicell/doc.report.json").write_text(json.dumps({
            "gaveUp": {"code": "fixture", "message": "Test refusal"},
        }))
        (self.root / "vermicell/doc.log").write_text("gave up: fixture — Test refusal\n")

        def save_rows(side, status, count=5, **overrides):
            self.write_review(*(
                {"obligation_index": i, "status": status, "evidence": "Review locator"}
                for i in range(count)
            ), **overrides)
            (self.root / "objects" / side / "doc.json").write_bytes(self.review.read_bytes())

        save_rows("calibre", "reviewed")
        save_rows("vermicell", "refused", epub_sha256=None)
        result = run(self.root, self.root, ids)
        self.assertEqual(result["all"]["vermicell"]["categories"]["table"]["reviews"]["refused"], 2)
        self.assertEqual(result["paired"]["calibre"]["evidence_packs"], 0)
        self.assertEqual(set(result["documents"]), {identifier})

        save_rows("calibre", "reviewed", count=4)
        with self.assertRaisesRegex(ValueError, "Missing obligation assessments"):
            run(self.root, self.root, ids)
        save_rows("calibre", "refused")
        with self.assertRaisesRegex(ValueError, "disagree with conversion refusal status"):
            run(self.root, self.root, ids)

    def test_duplicate_json_keys_are_rejected(self):
        self.review.write_text('{"assessments": [], "assessments": []}')
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            self.score()


if __name__ == "__main__":
    unittest.main()
