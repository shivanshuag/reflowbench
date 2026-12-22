from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from reflowbench.reading_flow import score_flow
from reflowbench.reflow_controls import write_epub
from reflowbench.semantic_score import score_epub


LEAD = "The committee heard conflicting evidence at the initial hearing."
DISCLOSURE = "The authors declared that no outside financial support influenced this report."
END = "The committee published the final report the following week."
NOTE = "The transcript includes the witnesses' complete statements."


class OrderChallengeTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.epub = Path(folder.name) / "challenge.epub"

    def test_interruption_needs_unique_outer_bounds_and_foreign_words_inside_block(self):
        graph = {"id": "example", "nodes": [
            {"id": key, "kind": "paragraph", "text": value}
            for key, value in (("lead", LEAD), ("moved", DISCLOSURE), ("end", END))
        ], "order": [["lead", "moved"], ["moved", "end"]]}
        rules = [{"members": ["moved"], "alternatives": [{"after": "end", "before": None}]}]
        left = "The authors declared that no"
        right = "outside financial support influenced this report."
        intrusion = "Measurements continued after sunset."
        for markup, expected in (
            (f"<p>{left} {intrusion}</p><p>{right}</p>", "invalid"),
            (f"<p>{left}</p><p>{intrusion}</p><p>{right}</p>", "unresolved"),
            (f"<p>{left} {intrusion}</p><p>Hours later.</p><p>{right}</p>", "unresolved"),
            (f"<p>{left} {intrusion}</p><p>{right}</p><p>{left}</p>", "unresolved"),
            (f"<p>{left} ...</p><p>{right}</p>", "unresolved"),
            (f"<p>{left}</p><p>{right}</p>", "alternative"),
        ):
            with self.subTest(markup=markup):
                write_epub(self.epub, f"<p>{LEAD}</p><p>{END}</p>{markup}")
                kwargs = {"placement_rules": rules, "placement_evidence": True}
                old = score_epub(self.epub, graph, **kwargs)["placement_order"]
                self.assertEqual(old["rules"][0]["status"],
                                 "alternative" if expected == "alternative" else "unresolved")
                strict = score_epub(self.epub, graph, **kwargs, strict_evidence=True)
                flow = score_flow(self.epub, graph, **kwargs, strict_evidence=True)
                self.assertEqual(flow["placement_order"], strict["placement_order"])
                [row] = strict["placement_order"]["rules"]
                self.assertEqual(row["status"], expected)
                if expected == "invalid":
                    self.assertEqual(row["reason"], "interrupted_member")
                    self.assertEqual(row["member_evidence"], {"moved": "interleaved_text"})
                    self.assertEqual(old["rules"][0]["member_evidence"],
                                     {"moved": "interrupted_text"})

    def write_navigation(self, content):
        namespace = ('<html xmlns="http://www.w3.org/1999/xhtml" '
                     'xmlns:epub="http://www.idpf.org/2007/ops"><body>')
        with ZipFile(self.epub, "w") as archive:
            archive.writestr("META-INF/container.xml",
                             '<container><rootfiles><rootfile full-path="book.opf"/>'
                             '</rootfiles></container>')
            archive.writestr("book.opf", '<package><manifest>'
                             '<item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/>'
                             '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" '
                             'properties="nav"/></manifest><spine><itemref idref="chapter"/></spine></package>')
            archive.writestr("chapter.xhtml", namespace + content + "</body></html>")
            archive.writestr("nav.xhtml", namespace + '<nav epub:type="toc" hidden="hidden">'
                             '<ol><li><a href="chapter.xhtml#intro">Introduction</a></li></ol></nav>'
                             '</body></html>')

    def test_hidden_duplicate_invalidates_target_in_hidden_epub3_contents(self):
        graph = {"id": "example", "order": [], "nodes": [
            {"id": "intro", "kind": "heading", "text": "Introduction",
             "level": 1, "parent": None, "toc": True},
        ]}
        for duplicate in ("", '<div hidden="hidden"><span id="intro">Another target</span></div>'):
            with self.subTest(duplicate=duplicate):
                self.write_navigation(f'{duplicate}<h1 id="intro">Introduction</h1>')
                baseline = score_epub(self.epub, graph, navigation_evidence=True)
                strict = score_epub(self.epub, graph, navigation_evidence=True, strict_evidence=True)
                self.assertEqual(baseline["toc"]["pairs"]["matched"], 1)
                self.assertEqual(strict["headings"]["labels"]["matched"], 1)
                self.assertEqual(strict["toc"]["labels"]["matched"], 1)
                self.assertEqual(strict["toc"]["pairs"]["matched"], int(not duplicate))
                self.assertEqual(strict["toc"]["link_evidence"]["unresolved_entries"], int(bool(duplicate)))

    def test_hidden_note_or_truncated_note_never_earns_complete_credit(self):
        graph = {"id": "example", "order": [], "nodes": [
            {"id": "lead", "kind": "paragraph", "text": LEAD},
            {"id": "marker", "kind": "noteref", "text": "1", "anchor": "lead"},
            {"id": "note", "kind": "note", "text": NOTE, "label": "1", "marker": "marker",
             "placements": ["book-end"]},
        ]}
        for duplicate, body, typed_links, target in (
            ("", NOTE, 1, "correct"),
            ("", NOTE.removesuffix("complete statements."), 1, "unverified"),
            ('<span hidden="hidden" id="note"/>', NOTE, 0, "broken"),
        ):
            with self.subTest(target=target):
                self.write_navigation(f'<p>{LEAD}<a id="marker" epub:type="noteref" href="#note">1</a></p>'
                                      f'{duplicate}<aside id="note" role="doc-footnote">{body}'
                                      '<a href="#marker">↩</a></aside>')
                result = score_epub(self.epub, graph, navigation_evidence=True, strict_evidence=True)["notes"]
                self.assertEqual(result["complete"]["matched"], int(target == "correct"))
                self.assertEqual(result["navigation"]["typed_round_trip"]["matched"], typed_links)
                self.assertEqual(result["navigation"]["source_anchored_targets"][target], 1)
