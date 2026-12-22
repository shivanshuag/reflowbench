from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts.fresh_review import read_labels, review_report
from scripts.reviewed_comparison import read_json, write_new


class FreshReviewTest(unittest.TestCase):
    def inputs(self):
        index, key, labels = {}, {}, {}
        samples = [
            ("calibre", "prose", "passed", "preserved"),
            ("calibre", "prose", "failed", "preserved"),
            ("calibre", "prose", "unknown", "damaged"),
            ("calibre", "inline_math", "passed", "damaged"),
            ("calibre", "inline_math", "failed", "unclear"),
            ("pymupdf", "inline_math", "failed", "damaged"),
            ("pymupdf", "inline_math", "unknown", "preserved"),
            ("pymupdf", "prose", "passed", "unclear"),
        ]
        for ordinal, (tool, axis, verdict, status) in enumerate(samples):
            alias = f"private-{ordinal}"
            identity = {"document_id": f"article-{ordinal}", "axis": axis,
                        "obligation_id": f"paragraph-{ordinal}"}
            index[alias] = {**identity, "epub": f"{alias}.epub", "reference": {"text": "Private source"}}
            key[alias] = {**identity, "verdict": verdict, "tool": tool, "population": ordinal + 1}
            labels[alias] = {"status": status, "page": None if status == "unclear" else 1,
                             "reason": "Independently observed review result.",
                             "paragraph_split": axis == "prose" if status != "unclear" else None}
        return index, key, labels

    def test_rates_use_determinate_machine_decisions_and_review_labels(self):
        report = review_report(*self.inputs())
        summary = report["aggregate"]
        self.assertEqual(summary["reviewed"], 8)
        self.assertEqual(summary["machine_abstentions"], {
            "total": 2, "review_statuses": {"preserved": 1, "damaged": 1, "unclear": 0},
        })
        for name in ("false_alarm_among_machine_failures", "miss_among_machine_passes",
                     "false_positive_rate", "false_negative_rate"):
            self.assertEqual(summary[name], {"numerator": 1, "denominator": 2, "rate": 0.5})
        self.assertEqual(report["by_tool"]["vermicell"]["false_positive_rate"],
                         {"numerator": 0, "denominator": 0, "rate": None})

    def test_cli_joins_label_files_and_omits_private_fields(self):
        index, key, labels = self.inputs()
        with TemporaryDirectory() as folder:
            root = Path(folder)
            files = {
                "index": {"cases": index},
                "key": {"cases": key},
                "labels-one": dict(list(labels.items())[:4]),
                "labels-two": dict(list(labels.items())[4:]),
            }
            for filename, data in files.items():
                write_new(root / filename, data)
            result = root / "public.json"
            subprocess.run([sys.executable, "-m", "scripts.fresh_review",
                            "--index", str(root / "index"), "--key", str(root / "key"),
                            "--labels", str(root / "labels-one"), str(root / "labels-two"),
                            "--out", str(result)], check=True)
            data = result.read_bytes()
            self.assertNotIn(b"private-", data)
            self.assertNotIn(b".epub", data)
            self.assertNotIn(b"Private source", data)
            report = read_json(data)
            self.assertEqual(set(report["cases"][0]), {
                "status", "page", "reason", "paragraph_split", "tool", "axis", "verdict",
                "document_id", "obligation_id",
            })

    def test_rejects_missing_or_mismatched_cases_and_invalid_label_fields(self):
        index, key, labels = self.inputs()
        code = next(iter(index))
        with self.assertRaisesRegex(ValueError, "cover every"):
            review_report(index, key, {k: v for k, v in labels.items() if k != code})
        wrong_key = {**key, code: {**key[code], "document_id": "another-document"}}
        with self.assertRaisesRegex(ValueError, "identities differ"):
            review_report(index, wrong_key, labels)
        for change in ({"status": "unsure"}, {"page": True}, {"page": 0}, {"paragraph_split": 1}):
            with self.subTest(change=change):
                wrong_labels = {**labels, code: {**labels[code], **change}}
                with self.assertRaisesRegex(ValueError, "Invalid review label"):
                    review_report(index, key, wrong_labels)

    def test_rejects_duplicate_labels_within_or_across_files(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            first, second = root / "first", root / "second"
            first.write_text('{"alias": {}, "alias": {}}', encoding="utf-8")
            with self.assertRaises(ValueError):
                read_labels([first])
            first.write_text('{"alias": {}}', encoding="utf-8")
            write_new(second, {"alias": {}})
            with self.assertRaisesRegex(ValueError, "Duplicate review label"):
                read_labels([first, second])
