import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.editorial import digest, load_plan
from reflowbench.editorial_controls import generate
try:
    import pymupdf
except ImportError:
    pymupdf = None


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("editorial_pilot", ROOT / "scripts" / "editorial_pilot.py")
pilot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pilot)


class EditorialPilotTests(unittest.TestCase):
    @unittest.skipIf(pymupdf is None, "requires review extra")
    def test_paired_controls_and_collision(self):
        with TemporaryDirectory() as tmp:
            reports = pilot.controls(Path(tmp))
        clean = reports["ordinary"]["clean"]
        self.assertEqual(clean["element_status_counts"], {"present": 7, "absent": 5})
        self.assertEqual(clean["phrase_findings"], [])
        self.assertEqual(clean["unexplained_span_count"], 0)
        damaged = reports["ordinary"]["damaged"]
        self.assertEqual(damaged["elements"]["body-3"]["status"], "missing")
        self.assertEqual(damaged["elements"]["hidden"]["status"], "leaked")
        self.assertEqual(damaged["elements"]["reading"]["status"], "present")
        self.assertEqual([finding["occurrences"] for finding in damaged["phrase_findings"]],
                         [2, 2, 1])
        self.assertEqual({folio["status"] for folio in damaged["numeric_exclusions"]},
                         {"standalone-folio-candidate"})
        collision = reports["header-collision"]["clean"]
        self.assertEqual(collision["elements"]["label"]["status"], "ambiguous")
        self.assertEqual(collision["phrase_findings"], [])

    def test_order_duplicates_and_numeric_context(self):
        elements = {
            "a": {"phrase": "First entry", "disposition": "retain"},
            "b": {"phrase": "Valve 103", "disposition": "retain"},
            "c": {"phrase": "Last entry", "disposition": "retain"},
            "d": {"phrase": "103", "disposition": "exclude"},
            "e": {"phrase": "104", "disposition": "exclude"},
        }
        result = pilot.diagnose("Valve 103\nFirst entry\n103\nID 104\nLast entry\nLast entry",
                          elements, ["a", "b", "c"])
        self.assertEqual(result["elements"]["a"]["status"], "misordered")
        self.assertEqual(result["elements"]["b"]["status"], "misordered")
        self.assertEqual(result["phrase_findings"], [{
            "kind": "extra-required-phrase-occurrences", "elements": ["c"],
            "occurrences": 2, "expected_required": 1,
        }])
        self.assertEqual([folio["status"] for folio in result["numeric_exclusions"]],
                         ["source-text-collision", "inline-token-unresolved"])

    @unittest.skipIf(pymupdf is None, "requires review extra")
    def test_claim_cannot_promote_draft_and_refusal_is_not_diagnosed(self):
        with TemporaryDirectory() as tmp:
            pack = Path(tmp)
            generate(pack)
            plan_path = pack / "plan.json"
            plan_path.write_bytes((pack / "annotations.json").read_bytes())
            plan = json.loads(plan_path.read_bytes())
            pdf = pack / "source.pdf"
            _, _, order = load_plan((pack / "reference.txt").read_bytes(), plan, pdf.read_bytes())
            evidence = {
                "id": pack.name, "tier": plan["tier"], "approval": {"approved": True},
                "source": {"sha256": plan["pdf_sha256"]},
                "transcription": {"reference_sha256": plan["source_sha256"]},
                "editorial": {"plan_sha256": digest(plan_path.read_bytes()), "target_order": order},
            }
            evidence_path = pack / "evidence.json"
            evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
            (pack / f"{pack.name}.refusal.json").write_text('{"reason":"declined"}',
                                                         encoding="utf-8")
            report = pilot.inspect_pack(pack, pdf, [pack])
            self.assertFalse(report["eligible"])
            self.assertIn("no verified editorial review record", report["eligibility_reason"])
            self.assertEqual(report["outputs"][0]["status"], "refused")
            self.assertNotIn("elements", report["outputs"][0])
            evidence["editorial"]["plan_sha256"] = "invalid"
            evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
            report = pilot.inspect_pack(pack, pdf, [pack])
            self.assertFalse(report["eligible"])
            self.assertEqual(report["outputs"], [])
