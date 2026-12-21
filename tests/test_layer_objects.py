from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from reflowbench.layer_objects import score_callouts, scoped_rows, tally


class LayerObjectsTests(unittest.TestCase):
    def epub(self, path, body):
        with ZipFile(path, "w") as book:
            book.writestr("META-INF/container.xml",
                          '<container><rootfile full-path="book.opf"/></container>')
            book.writestr("book.opf",
                          '<package><manifest><item id="chapter" href="chapter.xhtml" '
                          'media-type="application/xhtml+xml"/></manifest>'
                          '<spine><itemref idref="chapter"/></spine></package>')
            book.writestr("chapter.xhtml", f"<html><body>{body}</body></html>")
        return path

    def test_callout_content_and_destination_must_agree(self):
        graph = {"nodes": [
            {"id": "p", "kind": "paragraph", "text": "Compare Figure 1 to Figure 2."},
            {"id": "fig1", "kind": "figure", "text": "", "captions": ["cap1"]},
            {"id": "fig2", "kind": "figure", "text": "", "captions": ["cap2"]},
            {"id": "cap1", "kind": "caption", "text": "Figure 1. Baseline comparison."},
            {"id": "cap2", "kind": "caption", "text": "Figure 2. Later comparison."},
        ]}
        relations = [
            {"kind": "figure-callout", "source": "p", "target": "fig1", "label": "Figure 1"},
            {"kind": "figure-callout", "source": "p", "target": "fig2", "label": "Figure 2"},
        ]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "book.epub"
            for links, matched, wrong, unresolved, intact in [
                (("a", "b"), 2, 0, 0, 2),
                (("b", "a"), 0, 2, 0, 2),
                (("unknown", "missing"), 0, 1, 1, 1),
                (("dup", "dup"), 0, 2, 0, 0),
            ]:
                self.epub(path,
                          f'<p>Compare <a href="#{links[0]}">Figure 1</a> to '
                          f'<a href="#{links[1]}">Figure 2</a>.</p>'
                          '<figure id="a"><figcaption>Figure 1. Baseline comparison.</figcaption>'
                          '</figure><figure id="b"><figcaption>Figure 2. Later comparison.'
                          '</figcaption></figure><p id="unknown">An unrelated destination.</p>'
                          '<span id="dup"/><span id="dup"/>')
                counts = score_callouts(path, graph, relations)["dimensions"]
                self.assertEqual(counts["source_and_label"]["pass"], 2)
                self.assertEqual(counts["target_semantics"]["pass"], matched)
                self.assertEqual(counts["target_semantics"]["fail"], wrong)
                self.assertEqual(counts["target_semantics"]["unassessed"], unresolved)
                self.assertEqual(counts["link_integrity"]["pass"], intact)

    def test_same_label_at_distinct_sources_and_duplicate_reuse(self):
        graph = {"nodes": [
            {"id": "first", "kind": "paragraph", "text": "The first experiment cites 1."},
            {"id": "second", "kind": "paragraph", "text": "The other experiment cites 1."},
            {"id": "entry-a", "kind": "bibliography-entry", "text": "1. Alpha paper."},
            {"id": "entry-b", "kind": "bibliography-entry", "text": "1. Beta paper."},
        ]}
        relations = [
            {"kind": "bibliography-callout", "source": "first", "target": "entry-a", "label": "1"},
            {"kind": "bibliography-callout", "source": "second", "target": "entry-b", "label": "1"},
        ]
        destinations = '<ol><li id="entry-b">1. Alpha paper.</li><li id="entry-a">1. Beta paper.</li></ol>'
        with TemporaryDirectory() as directory:
            path = Path(directory) / "book.epub"
            first = '<p>The first experiment cites <a href="#entry-b">1</a>.</p>'
            second = '<p>The other experiment cites <a href="#entry-a">1</a>.</p>'
            self.epub(path, first + second + destinations)
            axes = score_callouts(path, graph, relations)["dimensions"]
            self.assertEqual(axes["target_semantics"]["pass"], 2)
            self.epub(path, first + second.replace("#entry-a", "#entry-b") + destinations)
            axes = score_callouts(path, graph, relations)["dimensions"]
            self.assertEqual(axes["target_semantics"]["pass"], 1)
            self.assertEqual(axes["target_semantics"]["fail"], 1)
            self.epub(path, first + destinations)
            axes = score_callouts(path, graph, [relations[0], dict(relations[0])])["dimensions"]
            self.assertEqual(axes["target_semantics"]["pass"], 1)
            self.assertEqual(axes["source_and_label"]["fail"], 1)
            graph["nodes"][1]["text"] = graph["nodes"][0]["text"]
            axes = score_callouts(path, graph, relations)["dimensions"]
            self.assertEqual(axes["source_and_label"]["unassessed"], 2)

    def test_note_marker_anchor_and_backlink(self):
        graph = {"nodes": [
            {"id": "p", "kind": "paragraph", "text": "A document with a marker."},
            {"id": "ref", "kind": "noteref", "text": "1", "anchor": "p"},
            {"id": "note", "kind": "note", "text": "A substantive note.", "label": "1"},
        ]}
        relation = {"kind": "note-callout", "source": "ref", "target": "note", "label": "1"}
        with TemporaryDirectory() as directory:
            path = self.epub(Path(directory) / "book.epub",
                             '<p>A document<a id="r" href="#n"><sup>[1]</sup></a> with a marker.</p>'
                             '<aside id="n">1. A substantive note. <a role="doc-backlink" '
                             'href="#r">↩</a></aside>')
            axes = score_callouts(path, graph, [relation])["dimensions"]
            self.assertEqual(axes["source_and_label"]["pass"], 1)
            self.assertEqual(axes["link_integrity"]["pass"], 1)
            self.assertEqual(axes["target_semantics"]["pass"], 1)

    def test_dimension_denominators_and_page_mapping(self):
        graph = {"nodes": [
            {"id": "chart", "kind": "figure", "page": 1, "source_ids": ["source-chart"]},
            {"id": "unmapped", "kind": "figure", "page": 2, "source_ids": ["source-chart"]},
        ]}
        overlay = {"categories": {"figures": {"nodes": ["chart", "unmapped"]}}}
        visual = {("figure", "source-chart", 1): [
            {"visual_fidelity": True, "accessible_equivalent": False},
        ]}
        rows = scoped_rows("figures", overlay, graph, visual, {})
        result = tally(rows, ["visual_fidelity", "accessible_equivalent", "association"])
        self.assertEqual(result["obligations"], 2)
        self.assertEqual(result["dimensions"]["visual_fidelity"]["pass"], 1)
        self.assertEqual(result["dimensions"]["accessible_equivalent"]["fail"], 1)
        self.assertEqual(result["dimensions"]["association"]["denominator"], 0)


if __name__ == "__main__":
    unittest.main()
