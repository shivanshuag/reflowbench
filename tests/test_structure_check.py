import importlib.util
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from reflowbench.structure_check import evaluate

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("jats_structure", ROOT / "scripts" / "jats_structure.py")
script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(script)
structure = script.structure


FIGURE = '<figure id="f"><img src="../images/a%20b.png"/><figcaption>Fig 1. First view.</figcaption></figure>'
SECOND = '<figure id="g"><img src="../images/a%20b.png"/><figcaption>Fig 2. Second view.</figcaption></figure>'
NESTED = '<table><tr><td>Inner</td></tr></table>'
ROW = '<tr><td headers="h">Value</td><td>Note</td></tr>'
TABLE = ('<table id="t"><caption>Table 1. Reading.</caption><thead>'
         '<tr><th id="h" colspan="2" scope="colgroup">Readings</th></tr></thead><tbody>'
         f'{ROW}<tr><td>Detail{NESTED}</td><td>Other</td></tr></tbody></table>')
HEADING = '<h2 id="s2">Results</h2>'
BODY = f'<h1 id="s1">Overview</h1>{FIGURE}{TABLE}{HEADING}{SECOND}'
EVIDENCE = structure(b"""<article><body><sec id="s1"><title>Overview</title>
  <fig id="f"><label>Fig 1</label><caption><p>First view.</p></caption></fig>
  <table-wrap id="t"><label>Table 1</label><caption><p>Reading.</p></caption>
  <table><thead><tr><th id="h" colspan="2" scope="colgroup">Readings</th></tr></thead>
  <tbody><tr><td headers="h">Value</td><td>Note</td></tr>
  <tr><td>Detail<table><tr><td>Inner</td></tr></table></td><td>Other</td></tr></tbody></table>
  </table-wrap>
  <sec id="s2"><title>Results</title>
  <fig id="g"><label>Fig 2</label><caption><p>Second view.</p></caption></fig>
  </sec></sec></body></article>""")
EVIDENCE["strict_float_order"] = True


class StructureCheckTest(unittest.TestCase):
    def evaluate(self, body, *, image=True, evidence=EVIDENCE):
        with TemporaryDirectory() as directory:
            epub = Path(directory) / "test.epub"
            with ZipFile(epub, "w") as archive:
                archive.writestr("META-INF/container.xml",
                                 '<container><rootfiles><rootfile full-path="book/book.opf"/></rootfiles></container>')
                archive.writestr("book/book.opf", """<package><manifest>
                  <item id="a" media-type="application/xhtml+xml" href="text/a.xhtml"/>
                  <item id="b" media-type="application/xhtml+xml" href="text/b.xhtml"/>
                  <item id="nav" media-type="application/xhtml+xml" properties="nav" href="toc.xhtml"/>
                  </manifest><spine><itemref idref="b"/><itemref idref="nav"/><itemref idref="a"/></spine></package>""")
                first, _, second = body.partition("|")
                archive.writestr("book/text/b.xhtml", f"<html><body>{first}</body></html>")
                archive.writestr("book/text/a.xhtml", f"<html><body>{second}</body></html>")
                archive.writestr("book/toc.xhtml", "<html><body><h1>Contents</h1></body></html>")
                if image:
                    archive.writestr("book/images/a b.png", b"packaged")
                    archive.writestr("book/images/other.png", b"other")
            return evaluate(epub, evidence)

    def test_clean_spine_in_package_order(self):
        result = self.evaluate(BODY.replace(HEADING, "|" + HEADING))
        self.assertEqual(result["status"], "pass", result)
        self.assertGreater(result["counts"]["pass"], 0)

    def test_damage(self):
        cases = {
            "swap figures": (f'<h1 id="s1">Overview</h1>{SECOND}{TABLE}{HEADING}{FIGURE}', "reading_order"),
            "swap captions": (BODY.replace("First view.", "Second view."), "figure_caption"),
            "swap headings": (f'{HEADING}{FIGURE}{TABLE}<h1 id="s1">Overview</h1>{SECOND}', "reading_order"),
            "flatten headings": (BODY.replace(HEADING, '<h1 id="s2">Results</h1>'), "heading_level"),
            "move table": (BODY.replace(TABLE, "") + TABLE, "reading_order"),
            "drop a row": (BODY.replace(ROW, ""), "table_row_count"),
            "change row group": (BODY.replace("thead", "tfoot"), "table_row_group"),
            "change span": (BODY.replace('colspan="2"', 'colspan="1"'), "table_cell"),
            "change header role": (BODY.replace("<th id=", "<td id=").replace("</th>", "</td>"), "table_cell"),
            "change header link": (BODY.replace('headers="h"', 'headers="other"'), "table_headers"),
            "move nested table": (BODY.replace(NESTED, "").replace("Other", "Other" + NESTED), "nested_table_cell"),
        }
        for mutation, (body, check) in cases.items():
            with self.subTest(mutation=mutation):
                result = self.evaluate(body)
                self.assertEqual(result["status"], "fail")
                self.assertIn(check, [d["check"] for d in result["details"] if d["status"] == "fail"])

    def test_float_relocation_without_strict_order_requires_review(self):
        evidence = {**EVIDENCE, "strict_float_order": False}
        result = self.evaluate(BODY.replace(TABLE, "") + TABLE, evidence=evidence)
        self.assertEqual(result["status"], "review")
        self.assertTrue(any(d["check"] == "reading_order" and d["status"] == "review"
                            for d in result["details"]))

    def test_image_digest_can_detect_swap_with_unchanged_captions(self):
        evidence = deepcopy(EVIDENCE)
        evidence["figures"][0]["image_sha256"] = [sha256(b"packaged").hexdigest()]
        evidence["figures"][1]["image_sha256"] = [sha256(b"other").hexdigest()]
        second = SECOND.replace("a%20b.png", "other.png")
        body = BODY.replace(SECOND, second)
        self.assertEqual(self.evaluate(body, evidence=evidence)["status"], "pass")
        swapped = body.replace(second, SECOND).replace(FIGURE, FIGURE.replace("a%20b.png", "other.png"))
        result = self.evaluate(swapped, evidence=evidence)
        self.assertEqual([d["check"] for d in result["details"] if d["status"] == "fail"],
                         ["figure_image", "figure_image"])

    def test_missing_package_assets(self):
        result = self.evaluate(BODY, image=False)
        self.assertEqual(result["status"], "fail")
        self.assertIn("book/images/a b.png", [d.get("member") for d in result["details"]])

    def test_unknown_and_ambiguous_mapping_require_review(self):
        for body in (BODY.replace(FIGURE, ""),
                     BODY.replace(HEADING, '<h2>Results</h2><h2>Results</h2>')):
            with self.subTest(body=body):
                result = self.evaluate(body)
                self.assertEqual(result["status"], "review", result)
                self.assertTrue(any(d["check"] == "mapping" and d["status"] == "review"
                                    for d in result["details"]))
