from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from reflowbench.visual_freeze import ATTESTATION, freeze, review_sheet, validate

try:
    import pymupdf
except ImportError:
    pymupdf = None


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


@unittest.skipIf(pymupdf is None, "requires reflowbench[review]")
class VisualFreezeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.manifest_path = self.root / "manifest.json"
        self.pilot_path = self.root / "pilot.json"
        self.decisions_path = self.root / "decisions.json"
        self.pdf = self.root / "article.pdf"
        self.xml = self.root / "article.xml"
        self.crop = self.root / "crop.png"
        bbox = [10, 10, 100, 50]
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((15, 25), "x = y  (1)")
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=pymupdf.Rect(bbox),
                                     colorspace=pymupdf.csRGB, alpha=False, annots=False)
            self.crop.write_bytes(pixmap.tobytes("png"))
            doc.save(self.pdf)
        self.xml.write_text('<article><body><disp-formula id="eq1"><label>(1)</label>'
                            '</disp-formula></body></article>')
        pin = {"candidate_id": "article", "doi": "10.0000/article",
               "pdf_sha256": digest(self.pdf), "jats_sha256": digest(self.xml)}
        self.pilot_path.write_text(json.dumps({"drafts": [pin]}))
        self.item = {"candidate_id": "article", "source_id": "eq1", "proposal_id": "eq1",
                     "kind": "display-math", "label": "(1)", "page": 1, "bbox_pt": bbox,
                     "crop_path": "crop.png", "sha256": digest(self.crop),
                     "width_px": pixmap.width, "height_px": pixmap.height,
                     "review_status": "unreviewed"}
        self.manifest = {
            "schema_version": 1, "source_pins": [pin], "pilot_pins_sha256": digest(self.pilot_path),
            "render": {"engine": "PyMuPDF", "version": pymupdf.VersionBind, "scale": 2,
                       "dpi": 144, "colorspace": "RGB", "alpha": False, "annots": False,
                       "format": "png"},
            "proposals": [self.item], "skipped": [], "preview_ids": ["eq1"],
        }

    def validate(self, *, context=False):
        self.manifest_path.write_text(json.dumps(self.manifest))
        return validate(self.manifest_path, self.pilot_path, self.root, self.root, context=context)

    def test_sheet_and_freeze(self):
        identity, previews = self.validate(context=True)
        sheet = review_sheet(identity, previews)
        self.assertEqual(sheet.count("data:image/png;base64,"), 2)
        decisions = {
            **identity, "reviewer": "Independent reviewer", "reviewer_kind": "machine",
            "attestation": ATTESTATION,
            "items": [{"candidate_id": "article", "source_id": "eq1",
                       "crop_sha256": self.item["sha256"], "decision": "uncertain",
                       "reason": "Footnote may be clipped", "uncertainty": "Footnote boundary"}],
        }
        self.decisions_path.write_text(json.dumps(decisions))
        frozen = freeze(identity, previews, self.decisions_path)
        self.assertEqual(frozen["reviewer_kind"], "machine")
        self.assertEqual(frozen["items"][0]["decision"], "uncertain")
        self.assertEqual(frozen["decisions_sha256"], digest(self.decisions_path))

        decisions["items"].clear()
        self.decisions_path.write_text(json.dumps(decisions))
        with self.assertRaisesRegex(ValueError, "exactly the preview scope"):
            freeze(identity, previews, self.decisions_path)

    def test_checks_crop_bytes_against_pdf_even_if_hash_updated(self):
        self.crop.write_bytes(b"substituted crop")
        self.item["sha256"] = digest(self.crop)
        with self.assertRaisesRegex(ValueError, "crop differs"):
            self.validate()

    def test_checks_jats_identity(self):
        self.item["label"] = "(2)"
        with self.assertRaisesRegex(ValueError, "JATS label mismatch"):
            self.validate()

    def test_checks_pinned_source_bytes(self):
        self.xml.write_bytes(self.xml.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "differs from pilot pin"):
            self.validate()
