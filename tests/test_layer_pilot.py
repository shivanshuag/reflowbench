"""Regression coverage for the integrated layer pilot's artifact binding."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from reflowbench.semantic_reference import ReferenceError
from scripts import layer_pilot


class LayerPilotTest(unittest.TestCase):
    def test_changed_pinned_report_fails_even_if_provenance_is_unchanged(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "component.json"
            original = {"matrix_sha256": layer_pilot.MATRIX_PIN, "matched": 3}
            path.write_text(json.dumps(original), encoding="utf-8")
            _, digest = layer_pilot.read(path)
            self.assertEqual(layer_pilot.pinned(path, digest), original)
            path.write_text(json.dumps({**original, "matched": 4}), encoding="utf-8")
            with self.assertRaisesRegex(ReferenceError, "component.json SHA-256 differs"):
                layer_pilot.pinned(path, digest)

    def test_matrix_artifact_status_and_digest_are_bound(self):
        tools = {
            tool: {"artifact": {"status": "returned", "epub_sha256": "same"}}
            for tool in layer_pilot.TOOLS
        }
        matrix = {"doc": {"tools": tools}}
        observations = {tool: {"artifact": dict(row["artifact"])} for tool, row in tools.items()}
        data = {"freeze_sha256": layer_pilot.LAYER_PIN, "matrix_sha256": layer_pilot.MATRIX_PIN,
                "documents": {"doc": {"tools": observations}}}
        validate = layer_pilot.check_component
        args = ("render5", data, layer_pilot.LAYER_PIN, matrix, {"doc": {}})
        validate(*args)
        for field, value in (("status", "refused"), ("epub_sha256", "different")):
            with self.subTest(field=field), patch.dict(observations["calibre"]["artifact"], {field: value}):
                with self.assertRaisesRegex(ReferenceError, "render5/doc/calibre matrix artifact"):
                    validate(*args)

    def test_freeze_pin_is_checked_before_verification(self):
        with TemporaryDirectory() as tmp, patch.object(layer_pilot, "verify_frozen") as verify:
            root = Path(tmp)
            freeze = root / "work/layers5/freeze.json"
            freeze.parent.mkdir(parents=True)
            freeze.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ReferenceError, "freeze.json SHA-256 differs"):
                layer_pilot.build(root)
            verify.assert_not_called()
