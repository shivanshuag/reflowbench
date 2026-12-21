import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.reading_flow import score_flow
from reflowbench.reading_text import score_text
from reflowbench.reflow_controls import write_epub

from scripts.reading_pilot import (
    BREAK_FILE, GEOMETRY_COUNTS, SETTINGS, TOOLS, break_inputs, counts, index_tasks,
    score_tasks, screen_fit,
)


class ReadingPilotTests(unittest.TestCase):
    def test_reader_tasks_validate_refusals_and_preserve_unknown(self):
        artifacts = {"doc": {tool: {"status": "returned"} for tool in TOOLS}}
        artifacts["doc"]["vermicell"]["status"] = "refused"
        row = {
            "doc": "doc", "id": "lookup", "task": "Find a value", "source": "page one",
            "expected": "A value", "tools": {
                "calibre": {"status": "pass", "reason": "Located"},
                "vermicell": {"status": "refused", "reason": "No EPUB"},
                "pymupdf": {"status": "unknown", "reason": "Illegible proof"},
            },
        }
        self.assertEqual(score_tasks(index_tasks([row], artifacts)["doc"], "pymupdf"),
                         {"expected": 1, "passed": 0, "failed": 0, "unknown": 1})
        with self.assertRaises(ValueError):
            index_tasks([row, row], artifacts)
        row["tools"]["vermicell"]["status"] = "unknown"
        with self.assertRaises(ValueError):
            index_tasks([row], artifacts)

    def test_screen_fit_distinguishes_local_scroll_clipping_and_scaling(self):
        settings = []
        for width, scale, height in sorted(SETTINGS):
            values = dict.fromkeys(GEOMETRY_COUNTS, 0)
            values.update(chapters=1, rendered_text_runs=2, text_runs_local_scroll=1)
            if scale == 2:
                values.update(requested_scale_text_runs=2, applied_scale_text_runs=2)
            settings.append(dict(width_css_px=width, font_scale=scale, height_css_px=height,
                                 counts=values))
        self.assertEqual(screen_fit(settings)["passed"], 4)
        settings[0]["counts"]["text_runs_clipped"] = 1
        settings[1]["counts"]["applied_scale_text_runs"] = 1
        settings[2]["counts"]["rendered_text_runs"] = 0
        self.assertEqual(screen_fit(settings)["passed"], 1)
        with self.assertRaises(ValueError):
            screen_fit(settings[:-1])
        with self.assertRaises(ValueError):
            screen_fit([*settings, settings[0]])

    def test_counts_reject_mismatched_totals_and_booleans(self):
        with self.assertRaises(ValueError):
            counts(dict(expected=2, passed=1, failed=0, unknown=0))
        with self.assertRaises(ValueError):
            counts(dict(expected=1, passed=True, failed=0, unknown=0))

    def test_same_words_can_pass_text_and_fail_flow(self):
        prose = "Harbor measurements showed a steady rise despite the recent change in wind."
        graph = {"nodes": [{"id": "p", "kind": "paragraph", "text": prose}], "order": []}
        overlay = {"policies": {"p": {"occurrences": 1, "severity": "major",
                                     "transforms": [], "representations": ["text"]}}}
        variants = (
            ("<em>steady</em> rise", (1, 0, 1, 0)),
            ("steady<br/>rise", (1, 0, 0, 1)),
            ("steady fall", (0, 1, 0, 0)),
        )
        with TemporaryDirectory() as folder:
            for replacement, expected in variants:
                with self.subTest(replacement=replacement):
                    epub = Path(folder) / "control.epub"
                    write_epub(epub, f"<p>{prose.replace('steady rise', replacement)}</p>")
                    text = score_text(epub, graph, overlay)
                    flow = score_flow(epub, graph)
                    self.assertEqual((text["passed"], text["failed"], flow["passed"],
                                      flow["splits"]), expected)

    def test_source_break_review_rejects_changed_evidence(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            supplement = root / BREAK_FILE
            supplement.parent.mkdir(parents=True)
            evidence = supplement.parent / "proof.png"
            evidence.write_bytes(b"original evidence")
            supplement.write_text(json.dumps({"doc": {
                "reference_sha256": "ref", "effective_sha256": "effective", "pdf_sha256": "pdf",
                "breaks": {"p": [5]}, "evidence": {"p": {
                    "reason": "Source line gap", "path": str(evidence.relative_to(root)),
                    "sha256": sha256(evidence.read_bytes()).hexdigest(),
                }},
            }}))
            graph = {"reference_sha256": "ref",
                     "nodes": [{"id": "p", "kind": "paragraph", "text": "First second."}]}
            arguments = (root, {"doc": "pdf"}, {"doc": (graph, {})}, {"doc": "effective"})
            binding, breaks = break_inputs(*arguments)
            self.assertEqual(breaks, {"doc": {"p": [5]}})
            self.assertEqual(binding["document_counts"], {"doc": 1})
            evidence.write_bytes(b"changed evidence")
            with self.assertRaises(ValueError):
                break_inputs(*arguments)
