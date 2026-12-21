from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.reading_flow import score_flow
from reflowbench.reflow_controls import write_epub


FIRST = "Harbor measurements showed a steady rise despite the recent change in wind."
SECOND = "Volunteers recorded the observations in a ledger at the end of the day."
THIRD = "Boats returned during the afternoon and the harbor master closed the gate."


class ReadingFlowTest(unittest.TestCase):
    def measure(self, html, *paragraphs, edges=(), permitted_breaks=None):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "flow.epub"
            write_epub(path, html)
            graph = {
                "nodes": [{"id": str(index), "kind": "paragraph", "text": text}
                          for index, text in enumerate(paragraphs)],
                "order": list(edges),
            }
            return score_flow(path, graph, permitted_breaks)

    def test_paragraph_and_wrap_controls(self):
        setups = (
            (f"<p>{FIRST}</p><p>{SECOND}</p>", 2, 0, 0),
            (f"<p>{FIRST.replace('rise despite', 'rise <span>despite</span>')}</p>"
             f"<p>{SECOND.replace('a ledger', 'a' + chr(10) + 'ledger')}</p>", 2, 0, 0),
            (f"<p>{FIRST.replace('rise despite', 'rise</p><p>despite')}</p>"
             f"<p>{SECOND}</p>", 1, 1, 0),
            (f"<p>{FIRST} {SECOND}</p>", 0, 0, 1),
        )
        for html, passed, splits, merges in setups:
            with self.subTest(html=html):
                result = self.measure(html, FIRST, SECOND)
                self.assertEqual((result["passed"], result["splits"], result["merges"]),
                                 (passed, splits, merges))

    def test_explicit_intentional_break(self):
        first = FIRST.replace("rise despite", "rise\ndespite")
        html = f"<p>{FIRST.replace('rise despite', 'rise<br/>despite')}</p>"
        self.assertEqual(self.measure(html, first)["passed"], 1)
        self.assertEqual(self.measure(html, FIRST)["splits"], 1)

    def test_reviewed_break_applies_only_at_its_offset(self):
        permitted = {"0": [FIRST.index("despite")]}
        expected_break = FIRST.replace("rise despite", "rise<br/>despite")
        result = self.measure(f"<p>{expected_break}</p>", FIRST, permitted_breaks=permitted)
        self.assertEqual(result["passed"], 1)
        additional_break = expected_break.replace("recent change", "recent<br/>change")
        result = self.measure(f"<p>{additional_break}</p>", FIRST, permitted_breaks=permitted)
        self.assertEqual(result["splits"], 1)
        with self.assertRaisesRegex(ValueError, "inside source text"):
            self.measure(f"<p>{FIRST}</p>", FIRST, permitted_breaks={"0": [len(FIRST)]})

    def test_shared_source_context_cannot_confirm_a_split(self):
        split = FIRST.replace("rise despite", "rise</p><p>despite")
        result = self.measure(f"<p>{split}</p>", FIRST + " " + FIRST)
        self.assertEqual((result["splits"], result["unknown"]), (0, 1))

    def test_hyphenated_split_with_unmatched_opening(self):
        html = "<p>Notes today showed a steady rise despite the rec-</p><p>ent change in wind, with extra details.</p>"
        self.assertEqual(self.measure(html, FIRST)["unknown"], 1)
        html = (
            "<p>Harbor readings showed a steady rise despite the re-</p>"
            "<p>cent change in wind, with extra details.</p>"
        )
        self.assertEqual(self.measure(html, FIRST)["splits"], 0)
        source = FIRST.replace("recent", "recently recorded")
        html = (
            "<p>Harbor readings showed a steady rise despite the recent-</p>"
            "<p>ly recorded change in wind, with extra details.</p>"
        )
        self.assertEqual(self.measure(html, source)["splits"], 1)

    def test_required_order_through_unmatched_intermediate(self):
        result = self.measure(f"<p>{THIRD}</p><p>{FIRST}</p>", FIRST, SECOND, THIRD,
                              edges=(("0", "1"), ("1", "2")))
        self.assertEqual((result["failed"], result["inversions"], result["unknown"]), (2, 1, 1))
        result = self.measure(f"<p>{THIRD}</p><p>{FIRST}</p>", FIRST, SECOND, THIRD)
        self.assertEqual((result["passed"], result["inversions"], result["unknown"]), (2, 0, 1))

    def test_typed_inline_note_keeps_paragraph_intact(self):
        note = '<span role="doc-footnote">Readings in meters.</span>'
        html = f"<section><header><p>{FIRST.replace('despite', note + 'despite')}</p></header></section>"
        self.assertEqual(self.measure(html, FIRST)["passed"], 1)

    def test_repeated_context_cannot_confirm_a_split(self):
        split = FIRST.replace("rise despite", "rise</p><p>despite")
        result = self.measure(f"<p>{split}</p><p>{FIRST}</p>", FIRST)
        self.assertEqual((result["splits"], result["unknown"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
