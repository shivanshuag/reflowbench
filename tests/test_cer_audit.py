from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.cer_audit import PINS, audit, check_legacy, load_report, remove_repeated_labels


REPORTS = Path(__file__).resolve().parents[1] / "work" / "first5" / "comparison"


class CerAuditTests(unittest.TestCase):
    def test_stale_report_rejected_before_analysis(self):
        document = "civic-qld-intensive"
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / document).mkdir()
            (root / document / "editorial.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "differs from the pinned input"):
                load_report(root, document)

    def test_legacy_mismatch_rejected(self):
        run = {
            "normalized_text": "abc",
            "editorial_metrics": {"bounded": 0, "edits": 0, "ref_chars": 3, "out_chars": 3},
        }
        with self.assertRaisesRegex(ValueError, "differ from the legacy"):
            check_legacy("abd", run)

    def test_delete_only_subsequent_labels(self):
        self.assertEqual(
            remove_repeated_labels("A: apple B: berry A: pear B: peach", ["A:", "B:"]),
            ([2, 2], "A: apple B: berry pear peach"),
        )

    @unittest.skipUnless(
        all((REPORTS / key / "editorial.json").is_file() for key in PINS),
        "Local first-five comparison reports are unavailable",
    )
    def test_pinned_diagnostics(self):
        results = {key: audit(key, load_report(REPORTS, key)) for key in PINS}
        banana = results["civic-qld-banana"]
        self.assertEqual(banana["output_label_counts"], [11, 10, 11])
        self.assertEqual(banana["deduplicated_labels"]["edits"], 2319)
        intensive = results["civic-qld-intensive"]
        self.assertEqual(intensive["shared_tokens"], 396)
        self.assertEqual(intensive["implementation_block_moved"]["edits"], 718)
        hal = results["hal-licenses-slides-fr"]
        self.assertEqual(hal["exact_phrases"], 13)
        self.assertTrue(hal["phrases_out_of_order"])
        self.assertEqual(hal["license_list_moved"]["edits"], 1080)
        plos = results["plos-one-0337884"]
        self.assertEqual(plos["without_raster_formula_text"]["edits"], 4754)
        self.assertEqual(plos["without_raster_formula_text_and_metadata_moved"]["edits"], 3869)
        refused = results["sbc-0087-ar-en"]
        self.assertTrue(refused["refused"])
        self.assertEqual(refused["edits"], refused["ref_chars"])
