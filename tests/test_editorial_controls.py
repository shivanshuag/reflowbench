import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.editorial import evaluate
from reflowbench.editorial_controls import COVERED, HEADER, VISIBLE, generate


class EditorialControlsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import pymupdf
        except ImportError as exc:
            raise unittest.SkipTest("requires the optional review extra") from exc
        cls.pymupdf = pymupdf

    def test_approved_and_damaged(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate(root)
            clean = self.report(root, "clean")
            damaged = self.report(root, "damaged")
            self.assertEqual(clean["gate"], "pass")
            self.assertEqual(clean["source_binding"], "pdf-bound")
            self.assertEqual(clean["elements"]["header-1"]["page"], 1)
            self.assertEqual(clean["elements"]["header-2"]["page"], 2)
            hidden = clean["elements"]["hidden"]
            reading = clean["elements"]["reading"]
            self.assertEqual(hidden["page"], reading["page"])
            self.assertEqual(hidden["bbox"][:2], reading["bbox"][:2])
            self.assertEqual(damaged["gate"], "regression")
            self.assertEqual(damaged["candidate"]["elements"]["body-3"]["status"], "missing")
            self.assertIn("hidden", damaged["candidate"]["leaked_exclusions"])
            self.assertLess(damaged["candidate"]["raw_metrics"]["edits"],
                            clean["candidate"]["raw_metrics"]["edits"])
            self.assertGreater(damaged["candidate"]["editorial_metrics"]["edits"], 0)

    def test_occurrence_collision_requires_review(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate(root, collision=True)
            report = self.report(root, "clean")
            self.assertEqual(report["gate"], "review")
            self.assertIn(HEADER, report["target"])
            self.assertEqual(report["candidate"]["elements"]["label"]["status"], "ambiguous")

    def test_pdf_paints_visible_correction_over_extractable_text(self):
        pymupdf = self.pymupdf
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate(root, collision=True)
            with pymupdf.open(root / "source.pdf") as pdf:
                self.assertEqual(len(pdf), 2)
                self.assertEqual(pdf[0].get_text().count(HEADER), 2)
                self.assertIn("103", pdf[0].get_text())
                self.assertIn("104", pdf[1].get_text())
                self.assertIn(COVERED, pdf[1].get_text())
                self.assertIn(VISIBLE, pdf[1].get_text())
                # At the corrected baseline, pixels past the visible reading
                # must be white, and the visible reading must leave dark pixels.
                page = pdf[1]
                visible = page.get_pixmap(clip=pymupdf.Rect(36, 58, 96, 76))
                covered = page.get_pixmap(clip=pymupdf.Rect(98, 58, 165, 76))
                self.assertLess(min(visible.samples), 100)
                self.assertEqual(set(covered.samples), {255})

    @staticmethod
    def report(root, candidate):
        return evaluate(
            (root / "reference.txt").read_bytes(),
            json.loads((root / "annotations.json").read_text(encoding="utf-8")),
            root / "clean.epub",
            root / f"{candidate}.epub",
            pdf=(root / "source.pdf").read_bytes(),
        )
