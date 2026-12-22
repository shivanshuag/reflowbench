from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from reflowbench.reflow_controls import write_epub
from scripts.reviewed_comparison import digest
from scripts.validation20 import add_diagnostics, diagnostic_totals, load_selection, paragraph_reference

FIRST = "Crews kept written records of the daily observations."
SECOND = "The harbor master checked those records every Friday."


class Validation20Test(unittest.TestCase):
    def test_selection_is_frozen(self):
        path = Path(__file__).resolve().parents[1] / "docs/validation20-selection.json"
        selection, ids = load_selection(path)
        self.assertEqual(len(ids), 20)
        self.assertTrue(set(ids).isdisjoint(selection["calibration_ids"]))
        with TemporaryDirectory() as folder:
            changed = Path(folder) / "selection.json"
            changed.write_bytes(path.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "selection SHA-256 differs"):
                load_selection(changed)

    def test_only_unique_plain_paragraphs_from_reviewed_body_enter_flow(self):
        jats = (
            f"<article><body><p>{FIRST}</p><sec><p>{SECOND}</p>"
            "<p>Keep <italic>italic</italic> out.</p><p>Unmatched paragraph.</p>"
            "<p>Repeated paragraph.</p><p>Repeated paragraph.</p>"
            "<p>Routed text.</p><p>Relocated text.</p>"
            "<fig><caption><p>Caption text.</p></caption></fig>"
            "</sec></body><back><p>Back matter.</p></back></article>"
        ).encode()
        phrases = [FIRST, SECOND, "Keep italic out.", "Repeated paragraph.", "Routed text.",
                   "Relocated text.", "Caption text.", "Back matter."]
        elements = {str(i): {"phrase": phrase, "disposition": "retain"}
                    for i, phrase in enumerate(phrases)}
        elements["5"]["disposition"] = "relocate"
        result = paragraph_reference(jats, elements, list(elements), {"4"})
        self.assertEqual([node["text"] for node in result["nodes"]], [FIRST, SECOND])
        self.assertEqual(result["order"], [("0", "1")])

    def test_refusal_and_missing_source_evidence_are_distinct(self):
        data = {"publisher_jats": f"<article><body><p>{FIRST}</p><p>{SECOND}</p></body></article>".encode()}
        elements = {"one": {"phrase": FIRST, "disposition": "retain"},
                    "two": {"phrase": SECOND, "disposition": "retain"},
                    "table": {"phrase": "Table text.", "disposition": "retain"}}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            tool = root / "calibre"
            tool.mkdir()
            path = tool / "sample.epub"
            write_epub(path, f"<p>{FIRST} {SECOND}</p>")
            row = {"id": "sample", "tools": {
                "calibre": {"artifact": {"status": "returned", "epub_sha256": digest(path.read_bytes())}},
                "vermicell": {"artifact": {"status": "refused", "refusal_sha256": "bound"}},
            }}
            add_diagnostics(SimpleNamespace(runs=root), row, (data, elements, list(elements), {"table"}))
            calibre = row["tools"]["calibre"]
            self.assertEqual(calibre["literal_editorial_units"]["passed"], 2)
            self.assertEqual(calibre["verified_plain_paragraphs"]["merges"], 1)
            self.assertEqual(row["tools"]["vermicell"], {
                "artifact": {"status": "refused", "refusal_sha256": "bound"},
            })
            unavailable = {"diagnostic_reference": {"verified_plain_paragraphs": None}}
            totals = diagnostic_totals([row, unavailable], "vermicell", "verified_plain_paragraphs")
            self.assertEqual(totals["documents_with_reference"], 1)
            self.assertEqual(totals["units_with_no_epub"], 2)
            self.assertEqual(totals["scored_documents"], 0)
