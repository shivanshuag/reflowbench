import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import doclang_parity


def put(root, name, value):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(value).encode())
    return sha256(path.read_bytes()).hexdigest()


class DocLangParityTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.scratch = Path(temporary.name)
        self.root = self.scratch / "original"
        self.restored = self.scratch / "restored"
        self.checkout = self.scratch / "staged"
        self.original_work = self.root / "work"

        self.decision = "recheck5/decision/scopes.json"
        self.graph = "recheck5/effective/example.json"
        self.breaks = "read5/paper/flow-breaks.json"
        self.tasks = [f"read5/{lane}/tasks.json" for lane in ("guides", "posters", "paper")]
        self.review_lock = "recheck5/lock.json"
        self.reader_lock = "read5/reader.lock.json"
        self.files = [self.decision, self.graph, self.breaks, *self.tasks,
                      self.review_lock, self.reader_lock]

        graph_pin = put(self.restored, self.graph, {"nodes": []})
        decision_pin = put(self.restored, self.decision, [])
        review_pin = put(self.restored, self.review_lock, {
            "inputs": {f"work/{self.decision}": decision_pin},
            "effective_sha256": {"example": graph_pin},
        })
        reader_pin = put(self.restored, self.reader_lock, {
            "task_files_sha256": {f"work/{name}": put(self.restored, name, []) for name in self.tasks},
            "flow_break_review": {"sha256": put(self.restored, self.breaks, {})},
        })
        pins = patch.multiple(doclang_parity, REVIEW_PIN=review_pin, READER_PIN=reader_pin)
        pins.start()
        self.addCleanup(pins.stop)
        for name in ("semantic5", "layers5"):
            (self.restored / name).mkdir()
            (self.original_work / name).mkdir(parents=True)
        for name in self.files:
            put(self.original_work, name, "original")
        self.evidence = "read5/paper/evidence.json"
        put(self.original_work, self.evidence, {"reviewed": True})

    def test_stages_restored_inputs_and_keeps_writes_in_scratch(self):
        previous = self.original_work / self.graph
        temporary = previous.with_suffix(".json.tmp")
        (self.restored / self.graph).with_suffix(".json.tmp").symlink_to(previous)
        temporary.symlink_to(previous)

        doclang_parity.stage(self.root, self.checkout, self.restored)

        staged_work = self.checkout / "work"
        for name in self.files:
            self.assertEqual((staged_work / name).read_bytes(), (self.restored / name).read_bytes())
        for name in ("semantic5", "layers5"):
            self.assertEqual((staged_work / name).resolve(), self.restored / name)
        evidence = staged_work / self.evidence
        self.assertTrue(evidence.resolve().is_relative_to(staged_work / "read5"))
        self.assertEqual(evidence.read_bytes(), (self.original_work / self.evidence).read_bytes())
        output = (staged_work / self.graph).with_suffix(".json.tmp")
        self.assertFalse(output.is_symlink())
        output.write_bytes(b"updated graph")
        output.replace(staged_work / self.graph)
        self.assertEqual(previous.read_bytes(), b'"original"')
        self.assertEqual((self.restored / self.graph).read_bytes(), b'{"nodes": []}')

    def test_rejects_corruption_or_missing_restored_files(self):
        for operation in ("corrupt", "remove"):
            for index, name in enumerate(self.files):
                with self.subTest(operation=operation, name=name):
                    path = self.restored / name
                    valid = path.read_bytes()
                    if operation == "corrupt":
                        path.write_bytes(b"{}\n")
                    else:
                        path.unlink()
                    try:
                        with self.assertRaises((OSError, ValueError)):
                            doclang_parity.stage(self.root, self.scratch / f"{operation}-{index}",
                                                 self.restored)
                    finally:
                        path.write_bytes(valid)

    def test_rejects_extra_effective_graph(self):
        put(self.restored, "recheck5/effective/extra.json", {})
        with self.assertRaisesRegex(ValueError, "Effective graph inventory differs"):
            doclang_parity.stage(self.root, self.checkout, self.restored)

    def test_run_rejects_restored_report_that_differs_from_publication(self):
        put(self.root / "docs", "report.json", {"count": 0})
        calls = []

        def replay(args, *, cwd, env, check):
            calls.append(cwd.name)
            Path(args[-1]).write_bytes(b'{"count": 0}' if cwd.name == "original" else b'{"count": false}')

        with (
            patch.object(doclang_parity, "REPLAYS", (("report", "score", ("--out",)),)),
            patch.object(doclang_parity, "stage", side_effect=lambda _, path, __: path.mkdir()),
            patch.object(doclang_parity.subprocess, "run", side_effect=replay),
        ):
            with self.assertRaisesRegex(ValueError, "restored report replay differs"):
                doclang_parity.run(self.root, self.restored)
        self.assertEqual(calls, ["original", "restored"])

    def test_run_rejects_original_as_restored(self):
        alias = self.scratch / "alias"
        alias.symlink_to(self.original_work)
        with self.assertRaisesRegex(ValueError, "staged separately"):
            doclang_parity.run(self.root, alias)
