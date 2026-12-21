from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.annotations import approve, digest, prepare, promote, validate
from reflowbench.registry import load_manifest

try:
    import pymupdf
except ImportError:
    pymupdf = None


@unittest.skipIf(pymupdf is None, "PyMuPDF is required for annotation rendering")
class AnnotationTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.pdf = self.root / "candidate.pdf"
        with pymupdf.open() as pdf:
            for text in ("First heading", "Second heading"):
                pdf.new_page().insert_text((50, 50), text)
            pdf.save(self.pdf)
        self.catalog = self.root / "catalog.jsonl"
        row = {
            "id": "test-document", "url": "https://example.org/sample.pdf",
            "sha256": sha256(self.pdf.read_bytes()).hexdigest(),
            "title": "Review test", "publisher": "ReflowBench", "type": "report",
            "languages": ["en"], "scripts": ["Latn"], "direction": "ltr",
            "multilingual": False, "licence": "CC0-1.0",
            "provenance": "https://example.org/terms", "features": [],
        }
        self.catalog.write_text(json.dumps(row) + "\n", encoding="utf-8")
        self.pack = self.root / "pack"
        prepare(self.catalog, "test-document", self.pdf, self.pack)

    def annotate(self, page, text, **changes):
        path = self.pack / "pages" / f"{page}.json"
        row = json.loads(path.read_text(encoding="utf-8"))
        row.update(
            transcription=text,
            regions=[{"kind": "heading", "bbox": [0, 0, 1, 0.25], "text": text}],
        )
        row.update(changes)
        path.write_text(json.dumps(row), encoding="utf-8")

    def sign(self, page):
        current = digest(self.pack, page)
        for reviewer in ("reviewer-a", "reviewer-b"):
            approve(self.pack, page, reviewer, current)

    def test_promote_requires_approved_reference_for_every_page(self):
        self.annotate(1, "First heading")
        self.sign(1)
        out = self.root / "reviewed"
        with self.assertRaisesRegex(ValueError, "page 2: transcription"):
            promote(self.pack, out)
        self.assertFalse(out.exists())
        self.annotate(2, "Second heading")
        self.sign(2)
        self.assertEqual(validate(self.pack), 2)
        manifest = promote(self.pack, out)
        row, = load_manifest(manifest)
        self.assertEqual(row["truth"], {"headings": ["First heading", "Second heading"]})
        self.assertEqual(
            (out / row["reference"]).read_text(encoding="utf-8"),
            "First heading\n\nSecond heading\n",
        )
        self.assertEqual((out / row["source"]).read_bytes(), self.pdf.read_bytes())

    def test_reject_stale_approval_and_duplicate_identity(self):
        self.annotate(1, "First heading")
        current = digest(self.pack, 1)
        approve(self.pack, 1, "reviewer-a", current)
        with self.assertRaises(FileExistsError):
            approve(self.pack, 1, " REVIEWER-A ", current)
        with self.assertRaisesRegex(ValueError, "two distinct"):
            validate(self.pack)
        self.annotate(1, "Edited heading")
        with self.assertRaisesRegex(ValueError, "digest differs"):
            approve(self.pack, 1, "reviewer-b", current)
        with self.assertRaisesRegex(ValueError, "stale approvals"):
            validate(self.pack)

    def test_reject_missing_page_changed_image_and_unresolved_items(self):
        self.annotate(1, "First heading", unresolved=["check typography"])
        with self.assertRaisesRegex(ValueError, "unresolved"):
            digest(self.pack, 1)
        self.annotate(1, "First heading", unresolved=[])
        self.sign(1)
        (self.pack / "pages" / "2.json").unlink()
        with self.assertRaises(FileNotFoundError):
            validate(self.pack)
        (self.pack / "pages" / "1.png").write_bytes(b"replacement")
        with self.assertRaisesRegex(ValueError, "stale or changed image"):
            digest(self.pack, 1)

    def test_rejects_malformed_page_json_and_geometry(self):
        self.annotate(1, "First heading", regions=[{"kind": "heading", "bbox": [0, 0, [], 1]}])
        with self.assertRaisesRegex(ValueError, "bounding box"):
            digest(self.pack, 1)
        (self.pack / "pages" / "1.json").write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "invalid annotation fields"):
            digest(self.pack, 1)

    def test_reviewed_blank_page_can_be_promoted_with_text_elsewhere(self):
        blank_pdf = self.root / "blank-page.pdf"
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((50, 50), "First heading")
            pdf.new_page()
            pdf.save(blank_pdf)
        row = json.loads(self.catalog.read_text(encoding="utf-8"))
        row["sha256"] = sha256(blank_pdf.read_bytes()).hexdigest()
        self.catalog.write_text(json.dumps(row) + "\n", encoding="utf-8")
        self.pack = self.root / "blank-pack"
        prepare(self.catalog, "test-document", blank_pdf, self.pack)
        self.annotate(1, "First heading")
        self.annotate(2, "", status="no-text", regions=[])
        with self.assertRaisesRegex(ValueError, "requires a reason"):
            digest(self.pack, 2)
        self.annotate(2, "", status="no-text", reason="Blank leaf", regions=[])
        self.sign(1)
        self.sign(2)
        manifest = promote(self.pack, self.root / "blank-promoted")
        row, = load_manifest(manifest)
        self.assertEqual(
            (manifest.parent / row["reference"]).read_text(encoding="utf-8"),
            "First heading\n",
        )

    def test_prepare_rejects_wrong_pdf_checksum(self):
        mismatch = self.root / "changed.pdf"
        mismatch.write_bytes(self.pdf.read_bytes() + b"garbage")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            prepare(self.catalog, "test-document", mismatch, self.root / "unused")
