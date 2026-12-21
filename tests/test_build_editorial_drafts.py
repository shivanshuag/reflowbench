import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from reflowbench.editorial import digest, validate_schema

try:
    import pymupdf
except ImportError:
    pymupdf = None


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("builder", ROOT / "scripts" / "build_editorial_drafts.py")
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


@unittest.skipIf(pymupdf is None, "requires review extra")
class BuilderTests(unittest.TestCase):
    def fixture(self, root, unresolved=()):
        pack = root / "example"
        pages = pack / "pages"
        pages.mkdir(parents=True)
        with pymupdf.open() as document:
            page = document.new_page()
            image = page.get_pixmap().tobytes("png")
            pdf = document.tobytes()
        (pack / "source.pdf").write_bytes(pdf)
        (pack / "candidate.jsonl").write_bytes(builder.json_bytes({"id": pack.name, "sha256": digest(pdf)}))
        (pages / "1.png").write_bytes(image)
        bbox = [0.1, 0.1, 0.5, 0.5]
        (pages / "1.json").write_bytes(builder.json_bytes({
            "page": 1, "pdf_sha256": digest(pdf), "image_sha256": digest(image),
            "status": "text", "unresolved": list(unresolved), "transcription": "آتَش\n2",
            "regions": [{"kind": "figure", "bbox": bbox},
                        {"kind": "body", "bbox": bbox, "text": "آتَش"},
                        {"kind": "footer", "bbox": bbox, "text": "2"}],
        }))
        return pack

    def test_preserves_text_visual_evidence_and_draft_tier(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pack = self.fixture(root)
            output = root / "output"
            region = {"disposition": "exclude", "reason": "Print folio"}
            evidence = builder.build_pack(pack, output, {"elements": {"p001-r003": region}})
            reference = (output / "reference.txt").read_bytes()
            self.assertEqual(reference.decode(), "آتَش\n2\n")
            self.assertEqual(evidence["tier"], "model-draft")
            self.assertIsNone(evidence["approval"])
            self.assertEqual(evidence["editorial"]["target_order"], ["p001-r002"])
            self.assertEqual(evidence["visual_obligations"][0]["id"], "p001-r001")
            self.assertEqual(evidence["transcription"]["reference_sha256"], digest(reference))

    def test_rejects_unresolved_page_and_anchor_overrides(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pack = self.fixture(root, ["unclear glyph"])
            output = root / "output"
            with self.assertRaisesRegex(ValueError, "requires a needs-review decision"):
                builder.build_pack(pack, output)
            with self.assertRaisesRegex(ValueError, "invalid profile fields"):
                builder.build_pack(pack, output, {"elements": {"p001-r002": {"page": 2}}})
            self.assertFalse(output.exists())


class CheckedInDraftTests(unittest.TestCase):
    def test_excerpt_evidence_is_consistent(self):
        corpus = ROOT / "corpus"
        books = [json.loads(line) for line in (corpus / "catalog" / "books.jsonl").read_text().splitlines()]
        hashes = {book["id"]: book["sha256"] for book in books}
        for document in ("sbc-0087-ar-en", "sbc-0302-fa-en"):
            with self.subTest(document=document):
                pack = corpus / "drafts" / document
                plan = json.loads((pack / "plan.json").read_bytes())
                validate_schema(plan)
                self.assertEqual(plan["source_sha256"], digest((pack / "reference.txt").read_bytes()))
                self.assertEqual(plan["pdf_sha256"], hashes[document])
                self.assertEqual(plan["tier"], "model-draft")
                self.assertEqual({entry["page"] for entry in plan["elements"]}, {2, 3})
                visuals = json.loads((pack / "visual-obligations.json").read_bytes())
                self.assertEqual({entry["page"] for entry in visuals}, {2, 3})
                self.assertEqual(len({entry["id"] for entry in visuals}), len(visuals))
                for entry in visuals:
                    x0, y0, x1, y1 = entry["bbox"]
                    self.assertTrue(0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1)
                    self.assertTrue(entry["obligation"].strip())
