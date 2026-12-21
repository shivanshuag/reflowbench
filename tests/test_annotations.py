from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.annotations import approve, digest, pilot, prepare, preview, promote, validate
from reflowbench.compare import run
from reflowbench.registry import load_manifest, write_pairs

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

    def test_pilot_ledger_and_scoring_tier(self):
        self.annotate(1, "First heading")
        self.annotate(2, "Second heading")
        first = self.pack
        second_pdf = self.root / "second.pdf"
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((50, 50), "Another heading")
            pdf.save(second_pdf)
        candidate = json.loads(self.catalog.read_text(encoding="utf-8"))
        candidate.update(id="second-document", sha256=sha256(second_pdf.read_bytes()).hexdigest())
        self.catalog.write_text(json.dumps(candidate), encoding="utf-8")
        self.pack = self.root / "second-pack"
        prepare(self.catalog, "second-document", second_pdf, self.pack)
        self.annotate(1, "Another heading")
        out = self.root / "pilot"
        manifest = pilot([first, self.pack], out, "example-model")
        rows = load_manifest(manifest)
        self.assertEqual([row["tier"] for row in rows], ["model-draft", "model-draft"])
        ledger = json.loads((out / "pilot-ledger.json").read_text(encoding="utf-8"))
        self.assertEqual(ledger["model"], "example-model")
        self.assertEqual(ledger["manifest_sha256"], sha256(manifest.read_bytes()).hexdigest())
        for row, document, pack in zip(rows, ledger["documents"], (first, self.pack)):
            self.assertEqual(document["source_sha256"], row["sha256"])
            self.assertEqual(
                document["reference_sha256"], sha256((out / row["reference"]).read_bytes()).hexdigest()
            )
            for page in document["pages"]:
                self.assertEqual(page["annotation_sha256"], digest(pack, page["page"]))
        before = self.root / "before"
        before.mkdir()
        for row in rows:
            (before / f'{row["id"]}.refusal.json').write_text('{"code": "unsupported"}')
        pairs = self.root / "pairs.jsonl"
        write_pairs(manifest, before, before, pairs)
        scores = self.root / "scores"
        run(pairs, scores, 1, "pdftotext")
        summary = json.loads((scores / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(set(summary["facets"]["tier"]), {"model-draft"})
        report = (scores / "summary.md").read_text(encoding="utf-8")
        self.assertIn("**Model-draft references.**", report.splitlines()[2])
        draft_pair, other_pair = [json.loads(line) for line in pairs.read_text().splitlines()]
        other_pair["tier"] = "synthetic"
        pairs.write_text(json.dumps(draft_pair) + "\n" + json.dumps(other_pair) + "\n")
        mixed = self.root / "mixed-scores"
        run(pairs, mixed, 1, "pdftotext")
        self.assertIn("**Mixed reference tiers.**", (mixed / "summary.md").read_text())
        with self.assertRaisesRegex(ValueError, "output already exists"):
            pilot([first], out, "example-model")

    def test_pilot_rejects_incomplete_duplicate_and_approved_packs(self):
        self.annotate(1, "First heading")
        out = self.root / "pilot"
        with self.assertRaisesRegex(ValueError, "page 2: transcription"):
            pilot([self.pack], out, "example-model")
        self.annotate(2, "Second heading", unresolved=["verify punctuation"])
        with self.assertRaisesRegex(ValueError, "unresolved"):
            pilot([self.pack], out, "example-model")
        self.annotate(2, "Second heading", unresolved=[])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            pilot([self.pack, self.pack], out, "example-model")
        with self.assertRaisesRegex(ValueError, "model"):
            pilot([self.pack], out, " ")
        self.sign(1)
        with self.assertRaisesRegex(ValueError, "human approvals"):
            pilot([self.pack], out, "example-model")
        self.assertFalse(out.exists())

    def test_preview_includes_incomplete_pages_and_escapes_annotation(self):
        self.annotate(1, "عنوان <script>alert(1)</script>", unresolved=["check <caption>"])
        out = self.root / "review.html"
        self.assertEqual(preview(self.pack, out), out)
        html = out.read_text(encoding="utf-8")
        self.assertEqual(html.count("data:image/png;base64,"), 2)
        self.assertIn("Page 2", html)
        self.assertIn('dir="auto"', html)
        self.assertIn("<summary>Regions</summary>", html)
        self.assertIn("عنوان &lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("check &lt;caption&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertEqual(list((self.pack / "approvals").iterdir()), [])
        with self.assertRaisesRegex(ValueError, "output already exists"):
            preview(self.pack, out)
