import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from reflowbench import doclang_bundle as bundle
from reflowbench.semantic_reference import ReferenceError


class DocLangBundleTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.semantic, self.layers, self.review, self.reader = (
            self.root / name for name in ("semantic5", "layers5", "recheck5", "read5")
        )
        self.pdfs, self.packs = self.root / "pdfs", self.root / "packs"
        self.destination = self.root / "bundle"
        self.graph = {
            "version": 1, "id": "sample", "pdf_sha256": "pdf", "reference_sha256": "reference",
            "pages": 1, "language": "en", "order": [], "uncertainties": [],
            "nodes": [
                {"id": "p", "kind": "paragraph", "page": 1, "bbox": [0, 0, 0.5, 0.5],
                 "text": "Original text", "section": None, "source_ids": ["line"]},
                {"id": "x", "kind": "exclude", "page": 1, "bbox": [0, 0.5, 1, 1],
                 "text": "Page furniture", "reason": "Repeated running title", "source_ids": []},
            ],
        }
        for root in (self.semantic, self.layers):
            bundle.write_files(root, {path: b"sample\n" if path == Path("ids") else b"{}\n"
                                      for path in bundle.frozen_paths(["sample"])})
        self.write_json(self.semantic / "final/sample.json", self.graph)
        self.graph["nodes"][0]["text"] = "Corrected text"
        self.effective = self.review / "effective/sample.json"
        effective_pin = self.write_json(self.effective, self.graph)
        decision = self.write_json(self.review / "decision/math.json", {})
        self.lock = {
            "version": 1, "effective_sha256": {"sample": effective_pin},
            "inputs": {"work/recheck5/decision/math.json": decision},
        }
        self.review_pin = self.write_json(self.review / "lock.json", self.lock)
        task_pins = {f"work/{path.as_posix()}": self.write_json(self.root / path, [])
                     for path in bundle.READER_TASKS}
        breaks = self.write_json(self.root / bundle.FLOW_BREAKS, {"sample": {
            "effective_sha256": effective_pin, "pdf_sha256": "pdf", "reference_sha256": "reference",
        }})
        self.reader_pin = self.write_json(self.root / bundle.READER_LOCK, {
            "version": 2, "element_lock_sha256": self.review_pin,
            "flow_break_review": {"sha256": breaks}, "task_files_sha256": task_pins,
        })
        self.frozen = self.enterContext(patch.object(bundle.layer_reference, "verify_frozen"))

    def write_json(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        data = bundle.json_bytes(value)
        path.write_bytes(data)
        return bundle.digest(data)

    def run_stage(self, stage, *, manifest_pin=None, output=None, with_reader=True):
        roots = {} if manifest_pin else {
            "review_root": self.review, "review_lock_sha256": self.review_pin,
        }
        if roots and with_reader:
            roots.update(reader_root=self.reader, reader_lock_sha256=self.reader_pin)
        return bundle.run(stage, None if manifest_pin else self.semantic,
                          None if manifest_pin else self.layers, self.pdfs, self.packs,
                          self.destination, output, manifest_pin, **roots)

    def test_corrected_projection_and_byte_exact_restore(self):
        count, pin = self.run_stage("export")
        self.assertEqual(count, 1)
        self.assertEqual(self.run_stage("verify"), (count, pin))
        doc = self.destination / "documents/sample"
        root = ET.fromstring(doc.joinpath("ground-truth.dclg").read_bytes())
        sidecar = json.loads(doc.joinpath("verification.json").read_bytes())
        self.assertIsNone(sidecar["node_locations"]["x"])
        self.assertIn("Corrected text", "".join(root.find(sidecar["node_locations"]["p"]).itertext()))
        output = self.root / "restored"
        self.run_stage("restore", output=output, manifest_pin=pin)
        for reference in (self.semantic, self.layers, self.review, self.reader):
            for original in reference.rglob("*"):
                if original.is_file():
                    self.assertEqual((output / original.relative_to(self.root)).read_bytes(),
                                     original.read_bytes())
        self.assertEqual(self.frozen.call_count, 3)
        self.assertEqual(self.frozen.call_args.args[-2:], (self.pdfs, self.packs))
        with self.assertRaises(FileExistsError):
            self.run_stage("restore", output=output, manifest_pin=pin)
        with self.assertRaises(FileExistsError):
            self.run_stage("export")

    def test_tampered_bundle_rejected_even_with_updated_inventory(self):
        _, pin = self.run_stage("export", with_reader=False)
        xml_path = "documents/sample/ground-truth.dclg"
        xml = self.destination / xml_path
        tampered = xml.read_bytes() + b"\n"
        xml.write_bytes(tampered)
        with self.assertRaisesRegex(ReferenceError, "bundle content differs"):
            self.run_stage("verify", manifest_pin=pin)
        manifest = self.destination / "manifest.json"
        inventory = json.loads(manifest.read_bytes())
        inventory["files"][xml_path] = bundle.digest(tampered)
        pin = self.write_json(manifest, inventory)
        with self.assertRaisesRegex(ReferenceError, "bundle projection differs"):
            self.run_stage("verify", manifest_pin=pin)

    def test_pinned_review_inputs_are_checked(self):
        original_pin = self.review_pin
        self.review_pin = "0" * 64
        with self.assertRaisesRegex(ReferenceError, "review lock digest differs"):
            self.run_stage("export")
        self.review_pin = original_pin
        task = self.root / bundle.READER_TASKS[0]
        contents = task.read_bytes()
        task.write_bytes(b"{}")
        with self.assertRaisesRegex(ReferenceError, "reader task file pins differ"):
            self.run_stage("export")
        task.write_bytes(contents)
        self.graph["nodes"][0]["id"] = "replacement"
        self.lock["effective_sha256"]["sample"] = self.write_json(self.effective, self.graph)
        with self.assertRaisesRegex(ReferenceError, "effective graph digest differs"):
            self.run_stage("export")
        self.review_pin = self.write_json(self.review / "lock.json", self.lock)
        with self.assertRaisesRegex(ReferenceError, "effective graph identity differs"):
            self.run_stage("export")
        self.assertFalse(self.destination.exists())

    def test_unsafe_manifest_path_rejected(self):
        self.destination.mkdir()
        pin = self.write_json(self.destination / "manifest.json", {
            "version": 1, "files": {"archive/../outside": "0" * 64},
        })
        with self.assertRaisesRegex(ReferenceError, "unsafe bundle path"):
            self.run_stage("verify", manifest_pin=pin)

    def test_symlink_rejected(self):
        _, pin = self.run_stage("export", with_reader=False)
        lock = self.destination / "archive/recheck5/lock.json"
        lock.unlink()
        lock.symlink_to(self.review / "lock.json")
        with self.assertRaisesRegex(ReferenceError, "unexpected bundle entry"):
            self.run_stage("verify", manifest_pin=pin)
