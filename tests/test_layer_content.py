from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZIP_STORED, ZipFile

from reflowbench.layer_content import obligations, score_epub


def make_epub(path, content):
    html = '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Test</title></head>'
    with ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=ZIP_STORED)
        archive.writestr("META-INF/container.xml", """
            <container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
              <rootfiles><rootfile full-path="book.opf"
                media-type="application/oebps-package+xml"/></rootfiles>
            </container>""")
        archive.writestr("book.opf", """
            <package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
              <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
                <dc:identifier id="id">urn:example:editorial-test</dc:identifier>
                <dc:title>Test</dc:title><dc:language>en</dc:language>
                <meta property="dcterms:modified">2026-01-01T00:00:00Z</meta>
              </metadata>
              <manifest>
                <item id="body" href="body.xhtml" media-type="application/xhtml+xml"/>
                <item id="nav" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/>
              </manifest>
              <spine><itemref idref="body"/></spine>
            </package>""")
        archive.writestr("body.xhtml", html + '<body id="body">' + content + "</body></html>")
        archive.writestr("nav.xhtml", html + """
            <body><nav xmlns:epub="http://www.idpf.org/2007/ops" epub:type="toc">
            <h1>Contents</h1><ol><li><a href="body.xhtml#body">Test</a></li></ol>
            </nav></body></html>""")


class LayerContentTest(unittest.TestCase):
    def score(self, content, specs):
        nodes, policies = [], {}
        for index, (text, kind, quota, severity, transforms) in enumerate(specs):
            key = str(index)
            nodes.append({"id": key, "text": text, "kind": kind})
            policies[key] = {"occurrences": quota, "severity": severity,
                             "transforms": transforms, "representations": ["text"]}
        rows, exclusions, unavailable = obligations({"nodes": nodes}, policies)
        self.assertEqual(unavailable, {})
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.epub"
            make_epub(path, content)
            return {mode: result["by_severity"]
                    for mode, result in score_epub(path, rows, exclusions).items()}

    def test_licensed_alternatives(self):
        specs = [
            ("café text", "paragraph", 1, "critical",
             ["unicode-normalization", "line-wrap-adjustment", "soft-hyphen-removal"]),
            ("some word", "paragraph", 1, "minor", ["reflow"]),
            ("extra gap", "paragraph", 1, "major", ["line-wrap-adjustment"]),
        ]
        scores = self.score("<p>café<br/><em>te­<br/>xt</em></p><p>some wo­rd</p><p>extra  gap</p>", specs)
        self.assertEqual(scores["strict"]["critical"]["matched"], 0)
        self.assertEqual(scores["licensed"]["critical"]["matched"], 1)
        self.assertEqual(scores["licensed"]["minor"]["missing"], 1)
        self.assertEqual(scores["licensed"]["major"]["missing"], 1)

    def test_symbol_damage_duplication_exclusion_and_dropped_repeat(self):
        specs = [
            ("A − B and ²", "paragraph", 1, "critical", ["unicode-normalization"]),
            ("A − B", "inline-math", 1, "critical", []),
            ("Same phrase", "paragraph", 1, "major", []),
            ("Same phrase", "paragraph", 1, "major", []),
            ("Other passage", "paragraph", 1, "minor", []),
            ("Running furniture", "exclude", 0, "minor", []),
        ]
        scores = self.score("<p>A - B and 2</p><p>Same phrase</p><p>Other passage</p>"
                            "<p>Other passage</p><p>Running furniture</p>"
                            "<p hidden='hidden'>Same phrase</p>", specs)
        for result in scores.values():
            self.assertEqual(result["critical"]["expected"], 1)
            self.assertEqual(result["critical"]["missing"], 1)
            self.assertEqual(result["major"]["matched"], 1)
            self.assertEqual(result["major"]["missing"], 1)
            self.assertEqual(result["minor"]["surplus_candidates"], 1)
            self.assertEqual(result["minor"]["excluded_candidates"], 1)

    def test_arabic_marks_are_preserved(self):
        specs = [
            ("قلب", "paragraph", 1, "minor", []),
            ("كِتاب", "paragraph", 1, "major", ["unicode-normalization"]),
            ("بَحر", "paragraph", 1, "critical", ["unicode-normalization"]),
        ]
        scores = self.score("<p>قلبُ</p><p>كتاب</p><p>بُحر</p>", specs)
        for result in scores.values():
            self.assertTrue(all(counts["missing"] == 1 for counts in result.values()))

    def test_one_span_cannot_be_both_parent_and_short_passage(self):
        scores = self.score("<p>Start <em>nested passage</em>.</p>", [
            ("Start nested passage.", "paragraph", 1, "major", []),
            ("nested passage", "paragraph", 1, "minor", []),
        ])
        self.assertEqual(scores["strict"]["major"]["matched"], 1)
        self.assertEqual(scores["strict"]["minor"]["matched"], 0)


if __name__ == "__main__":
    unittest.main()
