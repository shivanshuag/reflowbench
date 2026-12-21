import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("check_papers", ROOT / "scripts" / "check_papers.py")
pilot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pilot)


class PaperPilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.math_dir = self.root / "math"
        self.structure_dir = self.root / "structure"
        self.math_dir.mkdir()
        self.structure_dir.mkdir()
        self.row = {"candidate_id": "paper", "pdf_sha256": "a" * 64, "jats_sha256": "b" * 64}
        self.manifest = json.dumps({"drafts": [self.row]}).encode()
        self.math = {**self.row, "format_version": 1, "formulas": []}
        self.math_path = self.math_dir / "paper.json"
        self.math_path.write_text(json.dumps(self.math), encoding="utf-8")
        self.structure = dict.fromkeys(("sections", "tables", "figures", "xrefs"), [])
        self.structure_path = self.structure_dir / "paper.json"
        self.structure_path.write_text(json.dumps(self.structure), encoding="utf-8")

    def load(self):
        return pilot.load_pairs(self.math_dir, self.structure_dir, self.manifest)

    def test_rejects_inconsistent_sets_and_pins(self):
        self.math["jats_sha256"] = "c" * 64
        self.math_path.write_text(json.dumps(self.math), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "pin mismatch"):
            self.load()
        self.structure_path.unlink()
        with self.assertRaisesRegex(ValueError, "input sets must match"):
            self.load()

    def test_missing_failed_and_refusal_are_distinct(self):
        pairs = self.load()
        epub = self.root / "paper.epub"
        refusal = self.root / "paper.refusal.json"
        self.assertEqual(pilot.inspect_outputs(self.root, pairs)[0]["status"], "missing-epub")
        epub.write_bytes(b"invalid epub")
        failed = pilot.inspect_outputs(self.root, pairs)[0]
        self.assertEqual(failed["status"], "failed-output")
        self.assertIn("epub_sha256", failed)
        epub.unlink()
        refusal.write_text("{}", encoding="utf-8")
        self.assertEqual(pilot.inspect_outputs(self.root, pairs)[0]["status"], "refused")
