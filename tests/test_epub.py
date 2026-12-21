# Adapted for ReflowBench from Vermicell EPUB converters (see NOTICE).
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from reflowbench.epub import read_epub, score_structure


def fixture(path, a, b="", toc=""):
    def chapter(body):
        return f"""<html xmlns="http://www.w3.org/1999/xhtml"
        xmlns:epub="http://www.idpf.org/2007/ops">
        <head><title>Metadata</title></head><body>{body}</body></html>"""

    with ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", """
            <container><rootfiles><rootfile full-path="book/index.opf"/></rootfiles></container>
        """)
        z.writestr("book/index.opf", """
            <package xmlns="http://www.idpf.org/2007/opf">
            <manifest>
            <item id="b" href="chapters/b.xhtml"/>
            <item id="n" href="toc.xhtml" properties="nav"/>
            <item id="a" href="chapters/a%201.xhtml"/>
            </manifest>
            <spine><itemref idref="a"/><itemref idref="n"/><itemref idref="b"/></spine>
            </package>
        """)
        z.writestr("book/chapters/a 1.xhtml", chapter(a))
        z.writestr("book/chapters/b.xhtml", chapter(b))
        z.writestr("book/toc.xhtml", chapter(f'<nav epub:type="toc">{toc}</nav>'))


class SpineTest(unittest.TestCase):
    def read(self, *parts):
        with TemporaryDirectory() as d:
            path = Path(d) / "test.epub"
            fixture(path, *parts)
            return read_epub(path)

    def test_inline_and_block_text(self):
        book = self.read("""
            <p><b>un</b>bro<i>ken</i><script>skip</script> word<br/>終</p>
            <p dir="rtl">کتاب ۲</p><p>日本<span>語</span></p>
            <p><span hidden="">hidden</span>visible</p><pre>  a   b</pre>
            <nav>skip</nav><figure><img alt="ALT"/><figcaption>Caption</figcaption></figure>
        """, "<section>last</section>", '<a href="chapters/b.xhtml">duplicate</a>')
        self.assertEqual(book["text"].split(), "unbroken word 終 کتاب ۲ 日本語 visible a b Caption last".split())
        self.assertIn("a   b", book["text"])
        self.assertEqual(book["captions"], ["Caption"])
        for key in ("rtl_blocks", "figures", "images_with_alt", "code_blocks"):
            self.assertEqual(book["counts"][key], 1)

    def test_nav_links(self):
        book = self.read("""
            <h1 id="entrée">Title</h1>
            <a href="b.xhtml#note" epub:type="noteref">1</a>
            <a href="#missing">broken</a><a href="https://example.org/">URL</a>
        """, """
            <h2 id="other">Other</h2><aside epub:type="footnote" id="note">Note</aside>
        """, """
            <a href="chapters/a%201.xhtml#entr%C3%A9e">Title</a>
            <a href="chapters/b.xhtml#other">Unrelated</a>
            <a href="chapters/b.xhtml#bad">Broken</a>
        """)
        self.assertEqual(book["headings"], ["Title", "Other"])
        self.assertEqual(book["counts"]["links"], 3)
        self.assertEqual(book["counts"]["headings_in_nav"], 2)
        for key in ("nav_matched", "external_links", "broken_links", "notes", "noterefs", "broken_nav"):
            self.assertEqual(book["counts"][key], 1)

    def test_cell_and_table_accuracy(self):
        book = self.read("""
            <table><thead><tr><th>A</th><th>B</th></tr></thead>
            <tbody><tr><td>0</td><td><b>0</b></td></tr></tbody></table>
        """)
        self.assertEqual(book["text"].split(), ["A", "B", "0", "0"])
        scores = score_structure(book, {"tables": [[["B", "A"], ["0", "1"]]]})
        self.assertEqual(scores["tables_matched"], 0)
        self.assertEqual(scores["rows_matched"], 0)
        self.assertEqual(scores["cells_actual"], 4)
        self.assertEqual(scores["cells_matched"], 3)
        self.assertEqual(scores["cells_ordered"], 2)

    def test_nested_table_needs_inner_rows_in_the_annotated_parent_cell(self):
        expected_rows = [["A", "1"], ["B", "2"]]
        truth = {"nested_tables": [{
            "parent": [["Readings", "Notes"]], "row": 0, "column": 0,
            "rows": expected_rows,
        }]}
        first = "<tr><td>A</td><td>1</td></tr>"
        second = "<tr><td>B</td><td>2</td></tr>"
        grid = f"<table>{first}{second}</table>"
        for reading, notes, matched in (
            (grid, "", 1),
            ("", grid, 0),
            (f"<table>{second}{first}</table>", "", 0),
            ("<div>A 1 B 2</div>", "", 0),
        ):
            with self.subTest(reading=reading, notes=notes):
                book = self.read(f"<table><tr><td>Readings{reading}</td><td>Notes{notes}</td></tr></table>")
                self.assertEqual(score_structure(book, truth)["nested_tables_ordered"], matched)

    def test_scripts_and_math(self):
        book = self.read("""
            <p>x<sub>j</sub><sup>2</sup> =
            <math><semantics><mn>3</mn><annotation>extra</annotation></semantics></math></p>
        """)
        scored = score_structure(book, {
            "expressions": ["xj2 = 3", "xj2 = 3"], "superscripts": ["2"], "subscripts": ["j"]
        })
        self.assertEqual(book["expressions"], ["3"])
        self.assertEqual(scored["expressions_expected"], 2)
        self.assertEqual(scored["expressions_matched"], 1)
        self.assertEqual(scored["superscripts_matched"], 1)
        self.assertEqual(scored["subscripts_matched"], 1)

    def test_normalization_multiplicity_and_abstention(self):
        scored = score_structure({"headings": ["Café", "café", "More"]},
                                 {"headings": ["Cafe\u0301", "Café"]})
        self.assertEqual(scored, {"headings_expected": 2, "headings_actual": 3,
                                  "headings_matched": 1, "headings_ordered": 1})
        self.assertEqual(score_structure({}, {"headings": ["Lost"]})["headings_actual"], 0)
        self.assertEqual(score_structure({"headings": ["Unkeyed"]}, {}), {})


if __name__ == "__main__":
    unittest.main()
