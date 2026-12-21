"""Regression checks for the pinned element-review overlay."""

from collections import defaultdict

from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

from reflowbench.element_review import digest, encoded, indexed, validate_math, verify_lock


class ElementReviewTest(unittest.TestCase):
    def test_replay_requires_independent_lock_and_intact_annotations(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        tmp_path = Path(temporary.name)
        observation = tmp_path / "observation.json"
        public = tmp_path / "public.json"
        lock = tmp_path / "lock.json"
        observation.write_bytes(encoded({"evidence": "reviewed"}))
        public.write_bytes(encoded({"count": 1}))
        manifest = {"inputs": {observation.name: digest(observation)},
                    "public_report_sha256": digest(public)}
        lock.write_bytes(encoded(manifest))
        checksum = digest(lock)

        self.assertEqual(verify_lock(tmp_path, lock, public, checksum), manifest)
        with self.assertRaisesRegex(ValueError, "independent lock"):
            verify_lock(tmp_path, lock, public, "stale")

        observation.write_bytes(encoded({"evidence": "tampered"}))
        with self.assertRaisesRegex(ValueError, "locked input"):
            verify_lock(tmp_path, lock, public, checksum)
        manifest["inputs"][observation.name] = digest(observation)
        lock.write_bytes(encoded(manifest))
        with self.assertRaisesRegex(ValueError, "independent lock"):
            verify_lock(tmp_path, lock, public, checksum)


    def test_reject_duplicate_node_records(self):
        row = {"doc": "sample", "node": "math"}
        with self.assertRaisesRegex(ValueError, "duplicate"):
            indexed([row, row], ("doc", "node"))


    def test_table_offsets_are_cell_local_and_cannot_be_reused(self):
        nodes = {"table": {"kind": "table", "page": 1, "rows": [[{"text": "ax y"}]]}}
        node = {"kind": "inline-math", "scope": "table-cell", "anchor": "table", "page": 1}
        record = {"anchor": "table", "page": 1, "bbox": [0.1, 0.1, 0.2, 0.2],
                  "row": 0, "col": 0, "offset": 1, "end": 2, "span": "x",
                  "source_cell": "ax y", "cell_text": "ax y"}
        spans, placements = defaultdict(list), set()
        validate_math(record, node, nodes, spans, placements, 1)
        self.assertEqual(spans[("table", 0, 0)], [(1, 2)])
        with self.assertRaisesRegex(ValueError, "reused math bounds"):
            validate_math(record, node, nodes, spans, placements, 1)
        changed = {**record, "bbox": [0.2, 0.1, 0.3, 0.2]}
        with self.assertRaisesRegex(ValueError, "overlapping inline math spans"):
            validate_math(changed, node, nodes, spans, placements, 1)
        with self.assertRaisesRegex(ValueError, "invalid inline math span"):
            validate_math({**record, "offset": 3}, node, nodes, defaultdict(list), set(), 1)
        with self.assertRaisesRegex(ValueError, "invalid math cell"):
            validate_math({**record, "col": 1}, node, nodes, defaultdict(list), set(), 1)
