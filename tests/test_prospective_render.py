import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.prospective_render import TOOLS, merge


class ProspectiveRenderTest(unittest.TestCase):
    def test_merge_preserves_refusals_and_rejects_stale_observations(self):
        emitted = {"status": "returned", "epub_sha256": "pinned"}
        refusal = {"status": "refused", "report_sha256": "report", "log_sha256": "log"}
        refs = {
            "shared": dict.fromkeys(TOOLS, emitted),
            "partial": {**dict.fromkeys(TOOLS, emitted), "vermicell": refusal},
        }
        score = {"expected": 4, "passed": 3, "failed": 1, "unknown": 0}
        observed = {"epub_sha256": "pinned", "screen_fit": score}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name in TOOLS:
                rows = {identifier: observed for identifier, tools in refs.items()
                        if tools[name]["status"] == "returned"}
                (root / f"{name}-fit.json").write_text(json.dumps({"browser": "Chrome/test", "rows": rows}))
            result = merge(root, refs, "results-pin")
            self.assertEqual(result["results_sha256"], "results-pin")
            self.assertEqual(result["tools"]["calibre"]["all_rendered"]["expected"], 8)
            self.assertEqual(result["tools"]["calibre"]["common_rendered"], score)
            self.assertEqual(result["tools"]["vermicell"]["unrendered"], {"partial": refusal})
            path = root / "vermicell-fit.json"
            stale = json.loads(path.read_text())
            stale["rows"]["shared"]["epub_sha256"] = "different"
            path.write_text(json.dumps(stale))
            with self.assertRaisesRegex(ValueError, "EPUB pin differs"):
                merge(root, refs, "results-pin")
