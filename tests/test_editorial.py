import unittest
from pathlib import Path
from unittest.mock import patch

from reflowbench.editorial import digest, evaluate, load_plan


def plan_for(*items):
    source = " ".join(text for _, text, _, _ in items).encode()
    plan = {"version": 1, "tier": "synthetic", "source_sha256": digest(source), "elements": []}
    start = 0
    for key, text, disposition, extras in items:
        end = start + len(text) + (start + len(text) < len(source.decode()))
        plan["elements"].append(
            {"id": key, "start": start, "end": end, "disposition": disposition, **extras}
        )
        start = end
    return source, plan


class EditorialTests(unittest.TestCase):
    def result(self, fixture, before, after):
        path = Path("stub.epub")
        texts = [{"text": text} for text in (before, after) if text is not None]
        with patch("reflowbench.editorial.read_epub", side_effect=texts), patch.object(
            Path, "read_bytes", return_value=b"fixture"
        ):
            return evaluate(*fixture, path if before is not None else None,
                            path if after is not None else None)

    def test_exclusion_removal_and_body_loss(self):
        fixture = plan_for(
            ("one", "Café state.", "retain", {}),
            ("banner", "An exceptionally long running banner.", "exclude", {"reason": "Furniture"}),
            ("two", "Act.", "retain", {}),
        )
        before = fixture[0].decode()
        report = self.result(fixture, before, "Cafe\u0301 state.")
        self.assertLess(report["candidate"]["editorial_metrics"]["edits"],
                        report["baseline"]["editorial_metrics"]["edits"])
        self.assertEqual(report["gate"], "regression")
        self.assertIn({"element": "two", "reason": "missing"}, report["regressions"])
        clean = self.result(fixture, before, "Café state. Act.")
        self.assertEqual(clean["gate"], "pass")
        self.assertEqual(clean["baseline"]["leaked_exclusions"], ["banner"])

    def test_new_leak_despite_aggregate_improvement(self):
        fixture = plan_for(
            ("one", "A long required statement.", "retain", {}),
            ("banner", "Banner.", "exclude", {"reason": "Furniture"}),
            ("two", "Act.", "retain", {}),
        )
        report = self.result(fixture, "Act.", "A long required statement. Banner. Act.")
        self.assertEqual(report["gate"], "regression")
        self.assertIn({"element": "banner", "reason": "new exclusion leakage"}, report["regressions"])

    def test_unresolved_candidates(self):
        fixture = plan_for(("one", "Main.", "retain", {}))
        self.assertEqual(self.result(fixture, "", "")["gate"], "review")
        self.assertEqual(self.result(fixture, None, "Main.")["gate"], "review")
        self.assertEqual(self.result(fixture, "Main.", None)["gate"], "regression")
        self.assertEqual(self.result(fixture, "Main.", "Main. stray")["gate"], "regression")
        visual = plan_for(("one", "Main.", "retain", {}),
                          ("diagram", "Diagram.", "visual", {"reason": "Manual inspection"}))
        self.assertEqual(self.result(visual, "Main.", "Main.")["gate"], "review")

    def test_repeated_mixed_dispositions_are_ambiguous(self):
        fixture = plan_for(
            ("title", "Notebook.", "retain", {}),
            ("header", "Notebook.", "exclude", {"reason": "Running head"}),
        )
        report = self.result(fixture, "Notebook. Notebook.", "Notebook.")
        self.assertEqual(report["gate"], "review")
        self.assertEqual(report["candidate"]["elements"]["header"]["status"], "ambiguous")

    def test_schema_and_invariants(self):
        fixture = plan_for(
            ("note", "Note.", "relocate", {"after": "body"}),
            ("body", "Body.", "retain", {}),
        )
        source, plan = fixture
        self.assertEqual(load_plan(source, plan)[2], ["body", "note"])
        self.assertEqual(self.result(fixture, "Note. Body.", "Body. Note.")["gate"], "pass")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            load_plan(source + b" ", plan)
        plan["elements"][0]["after"] = "unlisted"
        with self.assertRaisesRegex(ValueError, "retained"):
            load_plan(source, plan)
        plan["elements"][0].pop("after")
        with self.assertRaisesRegex(ValueError, "Invalid editorial schema"):
            load_plan(source, plan)

    def test_pdf_binding_and_ranges(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("requires the optional review extra")
        with pymupdf.open() as document:
            document.new_page()
            pdf = document.tobytes()
        source, plan = plan_for(("body", "Body.", "retain", {}))
        plan["pdf_sha256"] = digest(pdf)
        element = plan["elements"][0]
        element.update(page=1, bbox=[0, 0.1, 1, 0.2])
        self.assertEqual(load_plan(source, plan, pdf)[2], ["body"])
        with self.assertRaisesRegex(ValueError, "Supply --pdf"):
            load_plan(source, plan)
        with self.assertRaisesRegex(ValueError, "PDF SHA-256"):
            load_plan(source, plan, b"wrong bytes")
        element["page"] = 2
        with self.assertRaisesRegex(ValueError, "page must be"):
            load_plan(source, plan, pdf)
        element["page"] = True
        with self.assertRaisesRegex(ValueError, "schema"):
            load_plan(source, plan, pdf)
        element["page"] = 1
        element["bbox"] = [0, 0, 0, 1]
        with self.assertRaisesRegex(ValueError, "positive-area"):
            load_plan(source, plan, pdf)
        del element["bbox"]
        with self.assertRaisesRegex(ValueError, "schema"):
            load_plan(source, plan, pdf)

    def test_cli_annotation_hash_and_duplicate_keys(self):
        import json
        import subprocess
        import sys
        import tempfile

        source, plan = plan_for(("body", "Body.", "retain", {}))
        plan["tier"] = "reviewed"
        annotation_bytes = json.dumps(plan, indent=1).encode() + b"\n"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reference = root / "reference.txt"
            reference.write_bytes(source)
            annotations = root / "annotations.json"
            annotations.write_bytes(annotation_bytes)
            command = [
                sys.executable, "-m", "reflowbench", "editorial", "--reference", str(reference),
                "--annotations", str(annotations), "--baseline", "-", "--candidate", "-",
                "--out", str(root / "out"),
            ]
            subprocess.run(command, check=True, capture_output=True)
            report = json.loads((root / "out" / "editorial.json").read_text())
            self.assertEqual(report["annotations_sha256"], digest(annotation_bytes))
            self.assertEqual(report["tier_status"], "unverified declaration")
            self.assertEqual(report["source_binding"], "unbound text-only")
            annotations.write_bytes(b'{"version":0,' + annotation_bytes[1:])
            run = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(run.returncode, 1)
            self.assertIn("Duplicate JSON key: version", run.stderr)
