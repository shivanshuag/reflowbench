from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from reflowbench.semantic_score import score_epub


FIRST = "The first chapter introduces the transport survey."
SECOND = "The second chapter explains the survey results."
NOTE_ONE = "Survey data were collected during the morning."
NOTE_TWO = "The observations exclude vehicles travelling overnight."


def graph():
    return {"id": "example", "order": [["intro", "results"]], "nodes": [
        {"id": "intro", "kind": "heading", "text": "Introduction", "level": 1, "parent": None, "toc": True},
        {"id": "results", "kind": "heading", "text": "Results", "level": 2, "parent": "intro", "toc": True},
        {"id": "one", "kind": "paragraph", "text": FIRST},
        {"id": "two", "kind": "paragraph", "text": SECOND},
    ]}


def xhtml(content):
    return ('<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
            '<body>' + content + '</body></html>')


def chapter(content=""):
    return f'<h1 id="intro">Introduction</h1><h2 id="results">Results</h2>{content}'


def ncx(child="chapter.xhtml#results"):
    return f"""<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>
      <navPoint><navLabel><text>Introduction</text></navLabel><content src="chapter.xhtml#intro"/>
        <navPoint><navLabel><text>Results</text></navLabel><content src="{child}"/></navPoint>
      </navPoint></navMap></ncx>"""


def nav(child="chapter.xhtml#results"):
    return xhtml(f"""<nav epub:type="toc" hidden="hidden"><ol>
      <li><a href="chapter.xhtml#intro">Introduction</a><ol>
        <li><a href="{child}">Results</a></li></ol></li></ol></nav>""")


class NavigationCalibrationTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "example.epub"

    def write(self, content, *, epub3=None, epub2=None, declared=True):
        toc = ' toc="ncx"' if epub2 is not None and declared else ""
        manifest = '<item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/>'
        if epub3 is not None:
            manifest += '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        if epub2 is not None:
            manifest += '<item id="ncx" href="book.ncx" media-type="application/x-dtbncx+xml"/>'
        package = (f'<package><manifest>{manifest}</manifest>'
                   f'<spine{toc}><itemref idref="chapter"/></spine></package>')
        with ZipFile(self.path, "w") as archive:
            archive.writestr("META-INF/container.xml",
                             '<container><rootfiles><rootfile full-path="book.opf"/></rootfiles></container>')
            archive.writestr("book.opf", package)
            archive.writestr("chapter.xhtml", xhtml(content))
            if epub3 is not None:
                archive.writestr("nav.xhtml", epub3)
            if epub2 is not None:
                archive.writestr("book.ncx", epub2)

    def test_spine_declared_ncx_and_hidden_epub3_toc(self):
        for formats in ({"epub2": ncx()}, {"epub3": nav()}, {"epub2": ncx(), "epub3": nav()}):
            with self.subTest(formats=formats.keys()):
                self.write(chapter(), **formats)
                self.assertEqual(score_epub(self.path, graph())["toc"]["pairs"]["matched"], 0)
                toc = score_epub(self.path, graph(), navigation_evidence=True)["toc"]
                self.assertEqual(toc["pairs"]["matched"], 2)
                self.assertEqual(toc["pairs"]["actual"], 2)
                self.assertEqual(toc["hierarchy"]["matched"], 2)
        self.write(chapter(), epub2=ncx(), declared=False)
        toc = score_epub(self.path, graph(), navigation_evidence=True)["toc"]
        self.assertEqual(toc["pairs"]["actual"], 0)
        self.write(chapter(), epub2="<malformed")
        result = score_epub(self.path, graph(), navigation_evidence=True)
        self.assertEqual(result["headings"]["labels"]["matched"], 2)
        self.assertEqual(result["toc"]["pairs"]["actual"], 0)

    def test_wrong_and_broken_toc_targets_do_not_fall_back(self):
        for child in ("chapter.xhtml#missing", "chapter.xhtml#intro", "https://example.test/#results"):
            for media in ("epub2", "epub3"):
                with self.subTest(child=child, media=media):
                    files = {"epub2": ncx(child)} if media == "epub2" else {"epub3": nav(child), "epub2": ncx()}
                    self.write(chapter(), **files)
                    toc = score_epub(self.path, graph(), navigation_evidence=True)["toc"]
                    self.assertEqual(toc["labels"]["matched"], 2)
                    self.assertEqual(toc["pairs"]["matched"], 1)
                    wrong = int(child == "chapter.xhtml#intro")
                    self.assertEqual(toc["link_evidence"], {
                        "resolved_entries": 1 + wrong, "unresolved_entries": 1 - wrong,
                        "wrong_heading_targets": wrong,
                    })

    def test_external_links_pair_labels_and_uris_once(self):
        expected = graph()
        expected["nodes"][2]["links"] = [
            {"text": "Survey", "href": "https://example.test"},
            {"text": "Survey", "href": "https://example.test"},
            {"text": "Contact", "href": "mailto:survey@example.test"},
        ]
        for content, matches, labels, uris in (
            ('<a href="https://example.test/">Survey</a><a href="mailto:survey@example.test">Contact</a>', 2, 2, 2),
            ('<a href="mailto:survey@example.test">Survey</a><a href="https://example.test">Contact</a>', 0, 2, 2),
            ('<a>Survey</a><a href="mailto:survey@example.test">Contact</a>', 1, 1, 1),
        ):
            with self.subTest(content=content):
                self.write(chapter(content))
                score = score_epub(self.path, expected, navigation_evidence=True)["external_links"]
                self.assertEqual(score["pairs"]["expected"], 3)
                self.assertEqual(score["pairs"]["matched"], matches)
                self.assertEqual(score["labels"]["matched"], labels)
                self.assertEqual(score["uris"]["matched"], uris)

    def test_functional_note_links_keep_target_identity_and_body_content_separate(self):
        expected = graph()
        for number, anchor, text in ((1, "one", NOTE_ONE), (2, "two", NOTE_TWO)):
            expected["nodes"].extend([
                {"id": f"ref{number}", "kind": "noteref", "text": str(number), "anchor": anchor},
                {"id": f"note{number}", "kind": "note", "text": text, "label": str(number),
                 "marker": f"ref{number}", "placements": ["book-end"]},
            ])
        for mode, functional, correct, wrong, broken, unverified in (
            ("exact", 2, 2, 0, 0, 0),
            ("swapped", 2, 0, 2, 0, 0),
            ("lost_text", 2, 1, 0, 0, 1),
            ("broken", 1, 1, 0, 1, 0),
        ):
            with self.subTest(mode=mode):
                first = 2 if mode == "swapped" else 1
                second = 1 if mode == "swapped" else 2
                destination = "missing" if mode == "broken" else f"note{first}"
                excerpt = NOTE_ONE.removesuffix("morning.") if mode == "lost_text" else NOTE_ONE
                self.write(chapter(f"""
                  <p>{FIRST}<a id="ref1" href="#{destination}" epub:type="noteref">1</a></p>
                  <p>{SECOND}<a id="ref2" href="#note{second}" epub:type="noteref">2</a></p>
                  <aside role="doc-footnote" id="note1">{excerpt}<a href="#ref{first}">↩</a></aside>
                  <aside role="doc-footnote" id="note2">{NOTE_TWO}<a href="#ref{second}">↩</a></aside>
                """))
                notes = score_epub(self.path, expected, navigation_evidence=True)["notes"]
                self.assertEqual(notes["navigation"]["typed_round_trip"]["matched"], functional)
                self.assertEqual(notes["navigation"]["source_anchored_targets"], {
                    "expected": 2, "unlocated": 0, "correct": correct, "wrong": wrong,
                    "broken": broken, "unverified": unverified,
                })
