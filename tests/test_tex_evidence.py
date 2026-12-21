from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("tex_evidence", ROOT / "scripts/tex_evidence.py")
tex_evidence = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tex_evidence)
evidence = tex_evidence.evidence


def records(pdf):
    digest = sha256(pdf).hexdigest()
    root = "https://alco.centre-mersenne.org"
    doi = "10.5802/alco.402"
    row = {"id": "alco-402", "title": "A test title", "sha256": digest,
           "url": f"{root}/item/{doi}.pdf"}
    source = {"id": "alco-402", "pdf_sha256": digest, "status": "retrieved", "kind": "tex",
              "url": f"{root}/article/{doi}/file/src/tex/ALCO_2025__8_1_17_0.tex"}
    return row, source


TEX = (
    rb"\documentclass[ALCO]{cedram}" + b"\n"
    rb"\title % inline comment" + b"\n"
    rb"[Short title]{A test title}" + b"\n"
    rb"\begin{document}" + b"\n"
    rb"% \[hidden\]" + b"\n"
    + "Équation ".encode() + rb"\[x=1\]" + b"\n"
    rb"\begin{align*}y&=2\end{align*}" + b"\n"
    rb"\end{document}" + b"\n"
)


class TexEvidenceTests(unittest.TestCase):
    def test_evidence_records_literal_byte_slices_and_title(self):
        pdf = b"test PDF"
        row, source = records(pdf)
        result = evidence(row, source, TEX, pdf)
        assert result["normalized_title_agrees"]
        assert result["local_pdf_verified"]
        assert result["tex_sha256"] == sha256(TEX).hexdigest()
        assert [item["line_start"] for item in result["equations"]] == [6, 7]
        for item in result["equations"]:
            assert TEX[item["byte_start"]:item["byte_end"]] == item["tex"].encode()

    def test_evidence_rejects_unbound_source_and_mismatched_pdf(self):
        row, source = records(b"test PDF")
        with self.assertRaisesRegex(ValueError, "Local PDF digest"):
            evidence(row, source, TEX, b"other PDF")
        source["url"] = source["url"].replace("alco.402", "alco.403")
        with self.assertRaisesRegex(ValueError, "publisher TeX route"):
            evidence(row, source, TEX)

    def test_pilot_inventory_aligns_with_catalog_and_source_audit(self):
        pilot = json.loads((ROOT / "docs/tex-evidence-pilot.json").read_text(encoding="utf-8"))
        catalog = (ROOT / "corpus/catalog/papers.jsonl").read_text(encoding="utf-8")
        sources = (ROOT / "corpus/sources/papers.jsonl").read_text(encoding="utf-8")
        catalog_pins = {row["id"]: row["sha256"] for row in map(json.loads, catalog.splitlines())}
        retrieved_pins = {
            row["id"]: row["pdf_sha256"]
            for row in map(json.loads, sources.splitlines())
            if row["id"].startswith("alco-") and (row["status"], row["kind"]) == ("retrieved", "tex")
        }
        self.assertEqual(len(pilot), 22)
        self.assertEqual([row["id"] for row in pilot], list(retrieved_pins))
        self.assertEqual(sum(row["display_excerpt_count"] for row in pilot), 2000)
        for row in pilot:
            with self.subTest(id=row["id"]):
                self.assertEqual(set(row), {
                    "id", "pdf_sha256", "tex_sha256", "normalized_title_agrees", "display_excerpt_count"
                })
                self.assertEqual(row["pdf_sha256"], retrieved_pins[row["id"]])
                self.assertEqual(row["pdf_sha256"], catalog_pins[row["id"]])
                self.assertRegex(row["tex_sha256"], r"^[a-f0-9]{64}$")
                self.assertIs(row["normalized_title_agrees"], True)
                self.assertIs(type(row["display_excerpt_count"]), int)
                self.assertGreaterEqual(row["display_excerpt_count"], 0)
        anchor = next(row for row in pilot if row["id"] == "alco-402")
        self.assertEqual(anchor["tex_sha256"], "3bf1eed3a64ced76855d6778ee8f5c612a54b4e39c81a1150f5d2def23fd1e74")
        self.assertEqual(anchor["display_excerpt_count"], 5)
