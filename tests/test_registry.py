import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from reflowbench.registry import coverage, load_manifest, write_pairs


class RegistryTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.manifest = self.root / "manifest.jsonl"
        pdf = b"%PDF-1.7\n"
        (self.root / "source.pdf").write_bytes(pdf)
        (self.root / "reference.txt").write_text("Hello العالم", encoding="utf-8")
        self.row = {
            "id": "example", "type": "article", "languages": ["en", "ar"],
            "scripts": ["Latn", "Arab"], "direction": "mixed", "multilingual": True,
            "publisher": "ReflowBench", "licence": "CC0-1.0", "source": "source.pdf",
            "sha256": hashlib.sha256(pdf).hexdigest(), "reference": "reference.txt",
            "tier": "synthetic", "features": ["bidi"],
            "truth": {"headings": ["Hello"], "tables": [[["Hello", ""]]]},
        }
        self.before = self.root / "before"
        self.after = self.root / "after"
        self.before.mkdir()
        self.after.mkdir()
        self.output = self.root / "reports" / "pairs.jsonl"

    def write(self, *rows):
        self.manifest.write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
        )

    def test_validate_cli_with_coverage(self):
        self.write(self.row)
        result = subprocess.run(
            [sys.executable, "-m", "reflowbench.registry", "validate", str(self.manifest)],
            capture_output=True, text=True, check=True,
        )
        summary = json.loads(result.stdout)
        self.assertEqual(summary, coverage([self.row]))
        self.assertEqual(summary["multilingual"]["languages"], {"ar": 1, "en": 1})
        self.assertEqual(summary["multilingual"]["scripts"], {"Arab": 1, "Latn": 1})
        self.assertEqual(summary["multilingual"]["types"], {"article": 1})
        self.assertEqual(summary["multilingual"]["directions"], {"mixed": 1})

    def test_rejects_bad_records(self):
        cases = (
            ({"sha256": "0" * 64}, "SHA-256 mismatch"),
            ({"licence": "unknown"}, "redistribution licence"),
            ({"tier": "external"}, "provenance URL"),
            ({"languages": ["en", "EN"]}, "regardless of case"),
            ({"multilingual": False}, "must match"),
            ({"truth": {"expressions": [" "]}}, "expressions"),
            ({"source": "../source.pdf"}, "within the corpus directory"),
        )
        for change, message in cases:
            with self.subTest(change=change):
                self.write(self.row | change)
                with self.assertRaisesRegex(ValueError, message):
                    load_manifest(self.manifest)
        self.write(self.row, self.row)
        with self.assertRaisesRegex(ValueError, "duplicate corpus ID"):
            load_manifest(self.manifest)

    def test_pair_requires_explicit_outcomes(self):
        self.write(self.row)
        (self.before / "example.epub").touch()
        with self.assertRaisesRegex(ValueError, "missing EPUB or explicit refusal"):
            write_pairs(self.manifest, self.before, self.after, self.output)
        self.assertFalse(self.output.exists())
        refusal = {"code": "unsupported-script", "reason": "Mixed directions"}
        marker = self.after / "example.refusal.json"
        marker.write_text(json.dumps(refusal), encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable, "-m", "reflowbench.registry", "pair", str(self.manifest),
                str(self.before), str(self.after), "--out", str(self.output),
            ],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(result.stdout, "")
        pair = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(pair["before"], "../before/example.epub")
        self.assertEqual(pair["reference"], "../reference.txt")
        self.assertEqual(pair["group"], "article")
        self.assertEqual(pair["truth"], self.row["truth"])
        self.assertIsNone(pair["after"])
        self.assertEqual(pair["after_refusal"], refusal)
        (self.after / "example.epub").touch()
        with self.assertRaisesRegex(ValueError, "both EPUB and refusal"):
            write_pairs(self.manifest, self.before, self.after, self.output)
        self.assertEqual(json.loads(self.output.read_text(encoding="utf-8")), pair)


if __name__ == "__main__":
    unittest.main()
