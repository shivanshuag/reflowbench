import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.reviewed_comparison import (
    VERIFIED_TRANSCRIPTION, digest, load_bundle, output, run, summary, write_new,
)


class ReviewedComparisonTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.args = argparse.Namespace(
            packs=root, pdfs=root, publisher=root, specification=root / "specification.md",
            manifest=root / "manifest.json", command="freeze", ids=["fixture"],
        )
        self.folder = root / "fixture"
        self.folder.mkdir()
        self.source = self.folder / "reference.txt"
        self.source.write_bytes(b"Fixture")
        self.pdf = root / "fixture.pdf"
        self.pdf.write_bytes(b"fixture PDF")
        self.args.specification.write_bytes(b"Fixture specification")
        self.plan = {"tier": "model-draft"}
        write_new(self.folder / "plan.json", self.plan)
        plan_sha = digest((self.folder / "plan.json").read_bytes())
        write_new(self.folder / "evidence.json", {
            "id": "fixture", "tier": "model-draft", "approval": None,
            "source": {"sha256": digest(self.pdf.read_bytes())},
            "transcription": {"reference_sha256": digest(self.source.read_bytes())},
            "editorial": {"plan_sha256": plan_sha, "target_order": ["body"]},
        })
        self.review = {
            "version": 1, "id": "fixture",
            "reviewer": {"human": False, "model": "fixture", "role": "independent reviewer"},
            "reviewed_sha256": {
                "plan": plan_sha, "pdf": digest(self.pdf.read_bytes()),
                "reference": digest(self.source.read_bytes()),
                "evidence": digest((self.folder / "evidence.json").read_bytes()),
                "editorial_specification": digest(self.args.specification.read_bytes()),
            },
            "pages": [{"page": 1, "checked": ["body"]}],
            "scope_approvals": {"body": {"status": "verified", "basis": "Page check"}},
            "exceptions": [], "disputed_items": [],
        }
        self.review_path = self.folder / "verification.json"
        for target, value in (("load_plan", ("Fixture", {}, ["body"])), ("pdf_page_count", 1)):
            mock = patch(f"scripts.reviewed_comparison.{target}", return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def test_full_page_coverage_and_source_hashes(self):
        write_new(self.review_path, self.review)
        self.assertEqual(load_bundle(self.args, "fixture")[0]["pages_checked"], 1)
        self.args.specification.write_bytes(b"Different specification")
        with self.assertRaisesRegex(ValueError, "hashes differ"):
            load_bundle(self.args, "fixture")
        self.args.specification.write_bytes(b"Fixture specification")
        self.review_path.unlink()
        self.review["pages"] *= 2
        write_new(self.review_path, self.review)
        with self.assertRaisesRegex(ValueError, "exactly once"):
            load_bundle(self.args, "fixture")

    def test_formula_audit_hashes_bind_to_the_bundle(self):
        publisher = self.folder.parent / "xml"
        publisher.mkdir()
        jats = publisher / "fixture.xml"
        jats.write_bytes(b"Fixture JATS")
        self.review["reviewed_sha256"]["publisher_jats"] = digest(jats.read_bytes())
        audit_path = self.folder / "math-verification.json"
        audit = {"version": 1, "id": "fixture", "reviewed_sha256": {
            key: self.review["reviewed_sha256"][key]
            for key in ("pdf", "reference", "evidence", "plan", "publisher_jats")
        }}
        write_new(audit_path, audit)
        self.review["reviewed_sha256"]["formula_audit"] = digest(audit_path.read_bytes())
        write_new(self.review_path, self.review)
        self.assertEqual(load_bundle(self.args, "fixture")[0]["sha256"]["formula_audit"],
                         digest(audit_path.read_bytes()))
        audit_path.unlink()
        self.review_path.unlink()
        audit["reviewed_sha256"]["reference"] = "0" * 64
        write_new(audit_path, audit)
        self.review["reviewed_sha256"]["formula_audit"] = digest(audit_path.read_bytes())
        write_new(self.review_path, self.review)
        with self.assertRaisesRegex(ValueError, "Formula audit input hashes differ"):
            load_bundle(self.args, "fixture")

    def test_manifest_tampering_and_duplicate_ids(self):
        write_new(self.review_path, self.review)
        self.args.ids *= 2
        with self.assertRaisesRegex(ValueError, "unique"):
            run(self.args)
        self.args.ids.pop()
        with patch("builtins.print"):
            run(self.args)
        self.args.command = "compare"
        self.args.freeze_sha256 = digest(self.args.manifest.read_bytes())
        self.review_path.unlink()
        self.review["exceptions"] = ["Changed after freeze"]
        write_new(self.review_path, self.review)
        with self.assertRaisesRegex(ValueError, "source bundle differs"):
            run(self.args)
        self.args.manifest.write_bytes(self.args.manifest.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "manifest SHA-256 differs"):
            run(self.args)

    def test_missing_output_is_distinct_from_refusal(self):
        with self.assertRaisesRegex(ValueError, "Missing EPUB and explicit refusal"):
            output(self.folder, "fixture")
        write_new(self.folder / "fixture.refusal.json",
                  {"id": "fixture", "refused": True, "reason": "Unsupported"})
        self.assertEqual(output(self.folder, "fixture")[1]["status"], "refused")
        (self.folder / "fixture.epub").touch()
        with self.assertRaisesRegex(ValueError, "Both EPUB and refusal"):
            output(self.folder, "fixture")

    def test_all_and_paired_bins_carry_bounds(self):
        def side(status, edits, bounded=False):
            score = {"edits": edits, "ref_chars": 10, "bounded": bounded}
            return {"status": status, "editorial_metrics": score, "raw_metrics": score}

        verified = dict.fromkeys(VERIFIED_TRANSCRIPTION, "verified")
        withheld = {**verified, "reference_transcription": "withheld"}
        bins = summary([
            {"baseline": side("returned", 2), "candidate": side("returned", 5, True),
             "layer_status": withheld, "disputed_item_count": 0},
            {"baseline": side("returned", 3), "candidate": side("refused", 10),
             "layer_status": verified, "disputed_item_count": 0},
            {"baseline": side("returned", 0), "candidate": side("returned", 0),
             "layer_status": verified, "disputed_item_count": 1},
        ])
        self.assertEqual(bins["paired"]["candidate"]["refused"], 0)
        self.assertEqual(bins["all"]["candidate"]["refused"], 1)
        self.assertEqual(bins["all"]["candidate"]["editorial_metrics"], {
            "edits": 15, "ref_chars": 30, "bounded_documents": 1, "bounded": True,
        })
        self.assertEqual(bins["verified_transcription_all"]["documents"], 1)
        self.assertEqual(bins["verified_transcription_paired"]["documents"], 0)
