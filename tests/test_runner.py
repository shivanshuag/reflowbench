import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile


class RunnerTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.manifest = self.root / "manifest.jsonl"
        self.source = self.root / "source.pdf"
        self.source.write_bytes(b"%PDF-1.7\n")
        self.source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        (self.root / "reference.txt").write_text("Hello", encoding="utf-8")
        self.manifest.write_text(json.dumps({
            "id": "example", "type": "article", "languages": ["en"], "scripts": ["Latn"],
            "direction": "ltr", "multilingual": False, "publisher": "ReflowBench",
            "licence": "CC0-1.0", "source": self.source.name, "sha256": self.source_hash,
            "reference": "reference.txt", "tier": "synthetic", "features": [],
        }) + "\n", encoding="utf-8")
        self.book = self.root / "input.epub"
        with ZipFile(self.book, "w") as book:
            book.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="book.opf"/></rootfiles></container>')
            book.writestr("book.opf", '<package><manifest><item id="body" href="page.xhtml"/></manifest><spine><itemref idref="body"/></spine></package>')
            book.writestr("page.xhtml", "<html><body><p>Hello</p></body></html>")
        self.converter = self.root / "converter.py"

    def convert(self, directory, script, *options):
        self.converter.write_text(script, encoding="utf-8")
        return subprocess.run(
            [
                sys.executable, "-m", "reflowbench", "run", str(self.manifest),
                "--out", str(directory), "--name", "demo", "--version", "1.0", *options,
                "--", sys.executable, str(self.converter), "{input}", "{output}", str(self.book),
            ],
            capture_output=True, text=True,
        )

    def ledger(self, directory):
        return json.loads((directory / "run.jsonl").read_text(encoding="utf-8"))

    def test_success_refusal_and_pairing(self):
        before, after = self.root / "before", self.root / "after"
        outcome = self.convert(before, """
from pathlib import Path
import shutil
import sys

source, destination, book = map(Path, sys.argv[1:])
assert source.is_absolute() and source.is_file()
assert destination.is_absolute() and destination.parent == Path.cwd()
assert source.parent != Path.cwd()
shutil.copyfile(book, destination)
""")
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        ledger = self.ledger(before)
        self.assertEqual(ledger["status"], "emitted")
        self.assertEqual(ledger["tool"], {"name": "demo", "version": "1.0"})
        self.assertEqual(ledger["source_sha256"], self.source_hash)
        self.assertEqual(ledger["output_sha256"], hashlib.sha256(self.book.read_bytes()).hexdigest())
        self.assertGreater(ledger["elapsed_seconds"], 0)

        outcome = self.convert(after, "raise SystemExit(2)\n", "--refusal-code", "2")
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertEqual(self.ledger(after)["status"], "refused")

        pairs = self.root / "pairs.jsonl"
        outcome = subprocess.run(
            [
                sys.executable, "-m", "reflowbench.registry", "pair", str(self.manifest),
                str(before), str(after), "--out", str(pairs),
            ],
            capture_output=True, text=True,
        )
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        pair = json.loads(pairs.read_text(encoding="utf-8"))
        self.assertEqual(pair["before"], "before/example.epub")
        self.assertIsNone(pair["after"])

        outcome = self.convert(before, "", "--refusal-code", "2")
        self.assertEqual(outcome.returncode, 2)
        self.assertIn("must be empty", outcome.stderr)

    def test_errors_leave_only_ledger(self):
        cases = {
            "exit": ("error", "raise SystemExit(2)\n", []),
            "invalid": (
                "error", 'import pathlib, sys\npathlib.Path(sys.argv[2]).write_text("bad")\n', [],
            ),
            "ambiguous": (
                "error", 'import pathlib, sys\npathlib.Path(sys.argv[2]).touch()\nraise SystemExit(2)\n',
                ["--refusal-code", "2"],
            ),
            "timeout": ("timeout", "import time\ntime.sleep(5)\n", ["--timeout", "0.1"]),
        }
        for label, (status, script, options) in cases.items():
            with self.subTest(label=label):
                output = self.root / label
                outcome = self.convert(output, script, *options)
                self.assertEqual(outcome.returncode, 1, outcome.stderr)
                self.assertEqual(self.ledger(output)["status"], status)
                self.assertEqual(sorted(path.name for path in output.iterdir()), ["run.jsonl"])


if __name__ == "__main__":
    unittest.main()
