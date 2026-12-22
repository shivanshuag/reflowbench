from collections import Counter
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from scripts.reviewed_comparison import digest

if find_spec("pymupdf"):
    import pymupdf

    from scripts.math_transfer import SELECTION, VERSIONS, input_bytes, load_references, read_selection


ROOT = Path(__file__).resolve().parents[1]
AXES = ("placement", "coverage", "structure", "joint")
STATES = {True: "passed", False: "failed", None: "unknown"}
SHA256 = r"\A[0-9a-f]{64}\Z"


class PublishedMathTransferTest(TestCase):
    def test_pinned_sources_and_public_transition_counts(self):
        selection = (ROOT / "docs/math-transfer-selection.json").read_bytes()
        selected = {row["id"]: row for row in json.loads(selection)["documents"]}
        earlier = [*sorted((ROOT / "corpus/catalog").glob("*.jsonl")),
                   ROOT / "docs/prospective20-selection.json", ROOT / "docs/validation20-selection.json"]
        earlier_catalog = "\n".join(path.read_text().lower() for path in earlier)
        self.assertEqual(len({row["publisher"] for row in selected.values()}), 2)
        for identifier, row in selected.items():
            for field in (identifier, row["doi"], row["pdf_sha256"], row["source_sha256"]):
                self.assertNotIn(field, earlier_catalog)

        report = json.loads((ROOT / "docs/math-transfer.json").read_bytes())
        self.assertEqual(set(report), {"version", "official", "comparison_revision",
                                      "scoring_code_sha256", "selection_sha256",
                                      "expected_per_tool", "documents", "tools"})
        self.assertIs(report["official"], False)
        self.assertEqual(report["comparison_revision"], json.loads(selection)["scorer_revision"])
        self.assertEqual(report["selection_sha256"], digest(selection))
        self.assertEqual(report["expected_per_tool"], 145)
        self.assertEqual(sum(row["inline_math"] for row in selected.values()), 145)
        self.assertEqual(set(report["documents"]), set(selected))
        self.assertEqual(set(report["tools"]), {"calibre", "pymupdf", "vermicell"})
        self.assertIn("reflowbench.dense_math", report["scoring_code_sha256"])
        for module, sha256 in report["scoring_code_sha256"].items():
            self.assertRegex(module, r"\A(?:reflowbench|scripts)(?:\.\w+)+\Z")
            self.assertRegex(sha256, SHA256)
        for identifier, document in report["documents"].items():
            self.assertEqual(set(document), {"reference", "tools"})
            self.assertEqual(set(document["tools"]), set(report["tools"]))
            reference = document["reference"]
            self.assertEqual(set(reference), {"pdf_sha256", "source_sha256", "reference_sha256",
                                              "evidence", "inline_math", "prose"})
            for key in ("pdf_sha256", "source_sha256", "inline_math"):
                self.assertEqual(reference[key], selected[identifier][key])
            self.assertRegex(reference["reference_sha256"], SHA256)
            self.assertTrue(all(type(value) is int for value in reference["evidence"].values()))
        for tool in report["tools"]:
            self.check_tool(tool, report, selected)

    def check_tool(self, tool, report, selected):
        summary = report["tools"][tool]
        self.assertEqual(set(summary), {"version", "ledger_sha256", "expected", "transitions",
                                       "remaining_unknown", "groups", "document_statuses",
                                       "scored_documents"})
        self.assertRegex(summary["version"], r"\A[\w.]+\Z")
        self.assertRegex(summary["ledger_sha256"], SHA256)
        pooled = {axis: Counter() for axis in AXES}
        groups, statuses = Counter(), Counter()
        for identifier, document in report["documents"].items():
            result = document["tools"][tool]
            artifact = result["artifact"]
            status = artifact["status"]
            statuses[status] += 1
            if status == "refused":
                self.assertEqual(set(result), {"artifact"})
                self.assertIn(set(artifact), ({"status", "refusal_sha256"},
                                              {"status", "report_sha256", "log_sha256"}))
                for key in artifact.keys() - {"status"}:
                    self.assertRegex(artifact[key], SHA256)
                continue
            self.assertIn(status, {"returned", "empty"})
            self.assertEqual(set(artifact), {"status", "epub_sha256"})
            self.assertRegex(artifact["epub_sha256"], SHA256)
            self.assertEqual(set(result), {"artifact", "expected", "slots", "transitions", "groups"})
            self.assertEqual(result["expected"], selected[identifier]["inline_math"])
            self.assertEqual(len(result["slots"]), result["expected"])
            counts = self.check_slots(result)
            self.assertEqual(counts, result["transitions"])
            for axis in AXES:
                pooled[axis].update(counts[axis])
            for group in result["groups"]:
                self.assertEqual(set(group), {"anchor_id", "slot_ids", "status", "resolved_slot_ids"})
                self.assertRegex(group["anchor_id"], r"\Aparagraph-\d+\Z")
                self.assertIn(group["status"], {"unique_split", "ambiguous_split", "unresolved_split"})
                self.assertTrue(set(group["resolved_slot_ids"]) <= set(group["slot_ids"]) <= result["slots"].keys())
                groups[group["status"]] += 1
        self.assertEqual(statuses, summary["document_statuses"])
        self.assertEqual(summary["scored_documents"], statuses["returned"] + statuses["empty"])
        self.assertEqual(summary["expected"], sum(pooled["joint"].values()))
        self.assertEqual(summary["transitions"], pooled)
        self.assertEqual(summary["groups"], groups)
        self.assertEqual(summary["remaining_unknown"], {axis: pooled[axis]["unknown_to_unknown"] for axis in AXES})

    def check_slots(self, result):
        counts = {axis: Counter() for axis in AXES}
        for identifier, slot in result["slots"].items():
            self.assertRegex(identifier, r"\Aparagraph-\d+-math-\d+\Z")
            self.assertEqual(set(slot), {"before", "after"})
            for stage in slot.values():
                self.assertEqual(set(stage), set(AXES))
                self.assertTrue(all(value is None or type(value) is bool for value in stage.values()))
                axes = [stage[axis] for axis in AXES[:-1]]
                joint = False if False in axes else True if all(axes) else None
                self.assertIs(stage["joint"], joint)
            for axis in AXES:
                before, after = slot["before"][axis], slot["after"][axis]
                if before is not None:
                    self.assertIs(before, after)
                counts[axis][f"{STATES[before]}_to_{STATES[after]}"] += 1
        return counts


@skipUnless(find_spec("pymupdf"), "requires the review extra")
class MathTransferTest(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def fixture(self):
        identifier = "pmc123"
        doi = "10.0000/fixture"
        license_url = "https://creativecommons.org/licenses/by/4.0/"
        left = "The published experiment measured "
        right = " during a single period of observation."
        source = f"""<article xmlns:mml="http://www.w3.org/1998/Math/MathML">
        <front><article-meta>
          <article-id pub-id-type="pmcid">{identifier.upper()}</article-id>
          <article-id pub-id-type="doi">{doi}</article-id>
          <permissions><license><license_ref>{license_url}</license_ref></license></permissions>
        </article-meta></front>
        <body><sec><p>{left}<inline-formula><mml:math><mml:mi>a</mml:mi></mml:math></inline-formula>
        and <inline-formula><mml:math><mml:mi>b</mml:mi></mml:math></inline-formula>{right}</p></sec></body>
        </article>""".encode()
        (self.root / "pdfs").mkdir()
        (self.root / "sources").mkdir()
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((36, 48), left + "a and b" + right, fontsize=9)
            pdf = document.tobytes()
        (self.root / "pdfs" / f"{identifier}.pdf").write_bytes(pdf)
        (self.root / "sources" / f"{identifier}.xml").write_bytes(source)
        return {"id": identifier, "doi": doi, "license_url": license_url,
                "pdf_sha256": digest(pdf), "source_sha256": digest(source),
                "inline_math": 2, "dense_paragraphs": 1, "dense_inline_math": 2}

    def test_selection_is_immutable(self):
        self.assertEqual(len(read_selection(SELECTION)), 2)
        changed = self.root / "selection.json"
        changed.write_bytes(SELECTION.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "selection SHA-256 differs"):
            read_selection(changed)

    def test_mismatched_inputs_fail_before_download_or_parsing(self):
        row = self.fixture()
        row["pdf_sha256"] = "0" * 64
        with patch("scripts.math_transfer.urlopen") as opener:
            with self.assertRaisesRegex(ValueError, "Pinned pdf differs"):
                input_bytes(self.root, row, "pdf", download=True)
            opener.assert_not_called()

    def test_pdf_context_and_dense_inventory_are_checked(self):
        row = self.fixture()
        with patch.dict(VERSIONS, {"pymupdf": pymupdf.__version__}):
            references = load_references(self.root, [row])
            self.assertEqual(references[row["id"]]["evidence"]["pdf_context_confirmed_formulas"], 2)
            row["dense_inline_math"] = 1
            with self.assertRaisesRegex(ValueError, "PDF-confirmed formula inventory differs"):
                load_references(self.root, [row])
