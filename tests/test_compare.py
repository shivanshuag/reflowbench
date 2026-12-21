# Adapted for ReflowBench from Vermicell EPUB converters (see NOTICE).
"""Regression checks for comparison, coverage, aggregation and publication."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from reflowbench import compare


def write_book(path, text):
    with ZipFile(path, "w") as book:
        book.writestr("META-INF/container.xml", """
            <container><rootfiles><rootfile full-path="content.opf"/></rootfiles></container>
        """)
        book.writestr("content.opf", """
            <package><manifest>
            <item id="a" href="book.xhtml" media-type="application/xhtml+xml"/>
            </manifest><spine><itemref idref="a"/></spine></package>
        """)
        book.writestr("book.xhtml", f"<html><body><h1>{text}</h1></body></html>")


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / "inputs.jsonl"
        self.out = self.root / "out"
        self.ref = self.root / "source.txt"
        self.ref.write_text("βeta", encoding="utf-8")
        write_book(self.root / "good.epub", "βeta")
        write_book(self.root / "bad.epub", "βta")
        self.pair = dict(id="example", reference="source.txt",
                         before="bad.epub", after="good.epub")

    def inputs(self, *rows):
        self.file.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def test_document_and_corpus_counts(self):
        self.inputs(dict(self.pair, truth={"headings": ["βeta"]}, group="papers"),
                    dict(self.pair, id="recovery", before=None),
                    dict(self.pair, id="loss", before="good.epub", after=None),
                    dict(self.pair, id="unavailable", before=None, after=None))
        compare.run(self.file, self.out, 2, "pdftotext", exact=True)
        summary = json.loads((self.out / "summary.json").read_text())
        self.assertTrue(summary["exact"])
        self.assertNotIn("labels", summary)
        self.assertNotIn("Per-document character error rate", (self.out / "summary.md").read_text())
        paired = summary["overall"]["paired"]
        self.assertEqual(paired["documents"], 1)
        self.assertEqual(paired["before"]["deletions"], 1)
        self.assertEqual(paired["after"]["headings_matched"], 1)
        self.assertEqual(paired["before"]["headings_matched"], 0)
        self.assertEqual(paired, summary["groups"]["papers"]["all"])
        all_rows = summary["overall"]["all"]
        self.assertEqual(all_rows["changes"]["edits"]["better"], 2)
        self.assertEqual(all_rows["changes"]["edits"]["worse"], 1)
        self.assertEqual(all_rows["before"]["edits"], 9)
        self.assertEqual(all_rows["after"]["edits"], 8)
        self.assertEqual(all_rows["after"]["refused"], 2)
        self.assertEqual(all_rows["after"]["ref_chars"], 16)
        self.assertIn("50.00000%", (self.out / "summary.md").read_text())
        self.assertEqual(len((self.out / "results.jsonl").read_text().splitlines()), 4)
        for output in self.out.iterdir():
            self.assertNotIn("βeta", output.read_text())
            self.assertNotIn(r"\u03b2eta", output.read_text())
        with self.assertRaises(ValueError):
            compare.run(self.file, self.out, 1, "pdftotext")

    def test_labeled_cli_report_escapes_text_and_shows_document_outcomes(self):
        self.inputs(dict(self.pair, id="z | <img>", after=None), self.pair)
        command = [
            sys.executable, "-m", "reflowbench", "compare", str(self.file), "--out", str(self.out),
            "--before-label", "Current [build]", "--after-label", "Candidate | beta",
        ]
        result = subprocess.run(command[:-2], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("must be supplied together", result.stderr)
        self.assertFalse(self.out.exists())
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = (self.out / "summary.md").read_text()
        self.assertIn("**Before** Current &#91;build&#93;", report)
        self.assertIn("**After** Candidate &#124; beta", report)
        self.assertIn("| example | 25.00000% (1 / 4) | 0.00000% (0 / 4) |", report)
        self.assertIn("| z &#124; &#60;img&#62; | 25.00000% (1 / 4) | 100.00000% (4 / 4) · Refusal |", report)
        self.assertNotIn("<img>", report)
        self.assertNotIn(str(self.root), report)
        summary = json.loads((self.out / "summary.json").read_text())
        self.assertEqual(summary["labels"], {"before": "Current [build]", "after": "Candidate | beta"})

    def test_metadata_facets_include_each_tag_once(self):
        self.inputs(
            dict(self.pair, languages=["el", "en", "el"], scripts=["Grek", "Latn"],
                 direction="ltr", type="pdf", tier="verified", multilingual=True),
            dict(self.pair, id="refusal", languages=["en"], scripts=["Latn"],
                 direction="ltr", type="pdf", tier="public", multilingual=False, after=None),
            dict(self.pair, id="untagged"),
        )
        compare.run(self.file, self.out, 1, "pdftotext")
        summary = json.loads((self.out / "summary.json").read_text())
        expected = {
            "language": {"el": (1, 1), "en": (2, 1)},
            "script": {"Grek": (1, 1), "Latn": (2, 1)},
            "direction": {"ltr": (2, 1)},
            "type": {"pdf": (2, 1)},
            "tier": {"verified": (1, 1), "public": (1, 0)},
            "multilingual": {"true": (1, 1), "false": (1, 0)},
        }
        actual = {
            facet: {label: (data["all"]["documents"], data["paired"]["documents"])
                    for label, data in groups.items()}
            for facet, groups in summary["facets"].items()
        }
        self.assertEqual(actual, expected)
        self.assertEqual(summary["overall"]["all"]["documents"], 3)
        rows = [json.loads(line) for line in (self.out / "results.jsonl").read_text().splitlines()]
        tagged = next(row for row in rows if row["id"] == "example")
        self.assertEqual(tagged["scripts"], ["Grek", "Latn"])
        self.assertIn("| Language | el | all |", (self.out / "summary.md").read_text())

    def test_rejects_invalid_facet_types(self):
        for invalid in ({"languages": "en"}, {"scripts": [4]}, {"direction": ""},
                        {"type": ["pdf"]}, {"tier": None}, {"multilingual": 0}):
            with self.subTest(invalid=invalid):
                self.inputs(dict(self.pair, **invalid))
                with self.assertRaises(ValueError):
                    compare.manifest(self.file)

    def test_reference_preserves_line_breaks(self):
        self.ref.write_bytes(b"a\r\nb")
        self.assertEqual(compare.reference_text(self.ref, ""), "a\r\nb")
        pdf = self.root / "input with spaces.PDF"
        with patch.object(compare.subprocess, "run") as run:
            run.return_value.stdout = b"a\n\fb"
            self.assertEqual(compare.reference_text(pdf, "tool"), "a\n\fb")
            self.assertEqual(run.call_args.args[0], ["tool", "-enc", "UTF-8", str(pdf.resolve()), "-"])
            self.assertTrue(run.call_args.kwargs["check"])

    def test_optional_samples_are_separate(self):
        self.inputs(self.pair)
        item = compare.manifest(self.file)[0]
        plain = compare.compare(item, "pdftotext")
        self.assertNotIn("samples", plain)
        row = compare.compare(item, "pdftotext", limit=1)
        self.assertEqual(row["before"], plain["before"])
        self.assertEqual(row["samples"]["after"], [])
        self.assertEqual(len(row["samples"]["before"]), 1)
        self.assertEqual(row["samples"]["before"][0]["ref_codepoint"], "U+0065")

    def test_regression_exit_preserves_reports(self):
        self.inputs(self.pair, dict(self.pair, id="reverse", before="good.epub",
                                    after="bad.epub", truth={"headings": ["βeta"]}))
        for strict in (False, True):
            out = self.root / str(strict)
            cmd = [sys.executable, "-m", "reflowbench.compare", str(self.file), "--out", str(out)]
            if strict:
                cmd.append("--fail-on-regression")
            result = subprocess.run(cmd, capture_output=True)
            self.assertEqual(result.returncode, 2 if strict else 0, result.stderr)
            self.assertEqual(json.loads((out / "summary.json").read_text())["regressed_documents"], 1)
            self.assertEqual(json.loads((out / "regressions.json").read_text()), {
                "reverse": {"more_edits": 1, "fewer_headings_ordered": 1}
            })

    def test_regression_directions(self):
        row = {"before": {"scored": 1, "book_tables": 4, "ledger_missed_ordered": 1},
               "after": {"scored": 1, "book_broken_links": 2, "book_broken_nav": 1}}
        self.assertEqual(compare.regression_reasons(row),
                         {"more_book_broken_links": 2, "more_book_broken_nav": 1})
        row["before"]["scored"] = row["after"]["scored"] = 0
        self.assertEqual(compare.regression_reasons(row), {})

    def test_blank_reference_excluded(self):
        self.ref.write_text(" \f\n")
        self.inputs(self.pair)
        compare.run(self.file, self.out, 1, "pdftotext")
        summary = json.loads((self.out / "summary.json").read_text())
        self.assertEqual(summary["overall"]["paired"]["documents"], 0)
        before = summary["overall"]["all"]["before"]
        self.assertEqual(before["empty_reference"], 1)
        self.assertEqual(before["scored"], 0)
        self.assertNotIn("edits", before)

    def test_identical_bytes_distinct_ledgers(self):
        (self.root / "copy.epub").write_bytes((self.root / "good.epub").read_bytes())
        self.inputs(dict(self.pair, before="copy.epub", ledger_before={"drops": 1},
                         ledger_after={"drops": 3}))
        with patch.object(compare, "read_epub", wraps=compare.read_epub) as read:
            row = compare.compare(compare.manifest(self.file)[0], "pdftotext")
            read.assert_called_once()
        self.assertEqual(row["before"]["ledger_drops"], 1)
        self.assertEqual(row["after"]["ledger_drops"], 3)

    def test_malformed_or_missing_inputs(self):
        for rows in ([], [self.pair, self.pair], [dict(self.pair, after="missing.epub")],
                     [{"id": "a", "reference": "source.txt", "before": None}],
                     [dict(self.pair, truth={"heading": ["Test"]})],
                     [dict(self.pair, truth={"nav": "Test"})],
                     [dict(self.pair, truth={"tables": [["A", "B"]]})],
                     [dict(self.pair, ledger_before={"drops": "one"})]):
            self.inputs(*rows)
            with self.assertRaises(ValueError):
                compare.manifest(self.file)

    def test_read_failure_publishes_no_summary(self):
        self.inputs(self.pair)
        (self.root / "bad.epub").write_bytes(b"invalid")
        with self.assertRaises(RuntimeError):
            compare.run(self.file, self.out, 1, "pdftotext")
        self.assertFalse((self.out / "summary.json").exists())


if __name__ == "__main__":
    unittest.main()
