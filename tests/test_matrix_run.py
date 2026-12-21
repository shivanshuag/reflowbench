import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.content_run import measure
from scripts.matrix_run import artifact, editorial_ordered, extra_exact_metrics, frozen_records, ledger
from scripts.reviewed_comparison import SCOPE, digest


class MatrixTests(unittest.TestCase):
    def test_damaged_output_counts_only_excess_unprotected_spans(self):
        first = "The complete source retains folio 14 in its main text."
        second = "A separate section describes its conclusions in detail."
        retained = [first, second, "Archive header"]
        excluded = {"14", "Archive header", "Rights notice", "header"}
        units = [{"id": str(index), "text": phrase} for index, phrase in enumerate(retained)]

        def check(text):
            counts, details = measure(units, text, False)
            return counts, extra_exact_metrics(units, retained, excluded, text, details["alignment"])

        _, clean = check(" ".join(retained))
        self.assertEqual(clean, dict.fromkeys(clean, 0))
        reordered, _ = check(f"{second} {first} Archive header")
        self.assertGreater(reordered["inversions"], 0)
        _, extras = check(f"{second} {first} {first} Archive header Rights notice 14")
        self.assertEqual(extras["exact_duplicate_output_chars"], len(first))
        self.assertEqual(extras["exact_exclusion_occurrences"], 2)
        self.assertEqual(extras["exact_exclusion_output_chars"], len("Rights notice") + 2)

    def test_missing_text_remains_unresolved(self):
        units = [{"id": "source", "text": "A source paragraph carries the reference material."}]
        empty, _ = measure(units, "", False)
        self.assertEqual(empty["unresolved_units"], 1)
        self.assertEqual(empty["refused_units"], 0)

    def test_manifest_pdf_and_epub_hash_mismatches(self):
        source = {"id": "sample", "sha256": {"pdf": digest(b"pdf")}}
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            manifest = folder / "frozen.json"
            manifest.write_text(json.dumps({
                "version": 1, "status": SCOPE, "official": False, "documents": [source],
            }))
            good_hash = digest(manifest.read_bytes())
            self.assertEqual(frozen_records(manifest, good_hash), [source])
            with self.assertRaisesRegex(ValueError, "manifest SHA-256"):
                frozen_records(manifest, digest(b"tampered"))
            row = {
                "id": "sample", "status": "emitted", "tool": {"name": "poppler", "version": "1"},
                "source_sha256": digest(b"wrong input"), "output_sha256": digest(b"original"),
            }
            path = folder / "run.jsonl"
            path.write_text(json.dumps(row) + "\n")
            with self.assertRaisesRegex(ValueError, "Ledger PDF hash"):
                ledger(folder, "poppler", [source])
            row["source_sha256"] = source["sha256"]["pdf"]
            line = json.dumps(row) + "\n"
            path.write_text(line * 2)
            with self.assertRaisesRegex(ValueError, "Duplicate ledger ID"):
                ledger(folder, "poppler", [source])
            path.write_text(line)
            metadata, entries = ledger(folder, "poppler", [source])
            self.assertEqual(metadata["ledger_sha256"], digest(path.read_bytes()))
            (folder / "sample.epub").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "EPUB SHA-256"):
                artifact(folder, "sample", entries["sample"])

    def test_editorial_ordered_is_exact_on_normalized_text(self):
        self.assertEqual(editorial_ordered("  Café\n  next", "Café nest"),
                         {"edits": 1, "ref_chars": 10, "bounded": False})
        self.assertEqual(editorial_ordered("a" * 10_000, "b" * 10_000),
                         {"edits": 10_000, "ref_chars": 10_000, "bounded": False})

    def test_invalid_native_refusal_hash_and_unexpected_failed_output(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report = folder / "sample.report.json"
            report.write_text(json.dumps({"gaveUp": {"code": "no-text", "message": "No text"}}))
            log = folder / "sample.log"
            log.write_text("gave up: no-text — No text\n")
            row = {"status": "refused", "output_sha256": None,
                   "report_sha256": digest(report.read_bytes()), "log_sha256": digest(log.read_bytes()),
                   "refusal": {"code": "converter-refused", "reason": "Converter exited with code 2."}}
            self.assertEqual(artifact(folder, "sample", row)[0]["status"], "refused")
            (folder / "sample.refusal.json").write_text(json.dumps(row["refusal"]))
            with self.assertRaisesRegex(ValueError, "Conflicting or incomplete"):
                artifact(folder, "sample", row)
            (folder / "sample.refusal.json").unlink()
            with self.assertRaisesRegex(ValueError, "Conflicting or incomplete"):
                artifact(folder, "sample", {key: value for key, value in row.items()
                                            if key != "report_sha256"})
            log.write_text("gave up: no-text — Changed\n")
            with self.assertRaisesRegex(ValueError, "Refusal artifact SHA-256"):
                artifact(folder, "sample", row)
            (folder / "sample.epub").write_bytes(b"partial")
            with self.assertRaisesRegex(ValueError, "Unexpected output"):
                artifact(folder, "sample", {"status": "error", "output_sha256": None})
