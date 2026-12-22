import io
import unittest
from zipfile import ZipFile

import pymupdf
from PIL import Image, ImageDraw

from reflowbench.visual_match import raster
from scripts.fresh_structure import (
    article_sources, caption_key, caption_locations, check_figures, check_tables, row_witnesses,
)
from scripts.jats_structure import structure
from scripts.visual_sources import Line


TABLE = """<table id="t"><caption>Table 1: Final observations.</caption>
<thead><tr><th colspan="2">Measurement summary</th></tr></thead>
<tbody><tr><td>Exposure group</td><td>123.5</td></tr>
<tr><td>Control group</td><td>721.4</td></tr></tbody></table>"""
JATS_TABLE = """<article><body><table-wrap id="t"><label>Table 1</label>
<caption>Final observations.</caption>
<table><thead><tr><th colspan="2">Measurement summary</th></tr></thead>
<tbody><tr><td>Exposure group</td><td>123.5</td></tr>
<tr><td>Control group</td><td>721.4</td></tr></tbody></table></table-wrap></body></article>"""
JATS_FIGURE = b"""<article><body><fig id="f"><label>Fig. 1</label>
<caption>A simple color pattern.</caption><graphic href="test.png"/>
</fig></body></article>"""


def spine(body, images=None):
    destination = io.BytesIO()
    with ZipFile(destination, "w") as archive:
        archive.writestr("META-INF/container.xml", '<container><rootfiles>'
                         '<rootfile full-path="book.opf"/></rootfiles></container>')
        archive.writestr("book.opf", '<package><manifest><item id="page" href="page.xhtml" '
                         'media-type="application/xhtml+xml"/></manifest>'
                         '<spine><itemref idref="page"/></spine></package>')
        archive.writestr("page.xhtml", f"<html><body>{body}</body></html>")
        for name, data in (images or {}).items():
            archive.writestr(name, data)
    return destination


def png(image):
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def pdf_with_figure(image, *, overlay=False, rotate=0):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        box = pymupdf.Rect(30, 30, 150, 110)
        page.insert_image(box, stream=png(image), rotate=rotate, keep_proportion=False)
        if overlay:
            page.draw_rect(pymupdf.Rect(55, 65, 65, 75), color=None, fill=(0, 0, 0))
        page.insert_text((30, 129), "Figure 1. A simple color pattern.")
        return pdf.tobytes()


class FreshStructureTest(unittest.TestCase):
    def test_caption_location_requires_prefix_and_counts_duplicates(self):
        key = caption_key("Fig. 1", "A simple color pattern.")
        left = Line("Figure 1. A simple", pymupdf.Rect(10, 10, 70, 20))
        continuation = Line("color pattern.", pymupdf.Rect(10, 23, 70, 33))
        unrelated = Line("Figure 1 shows results.", pymupdf.Rect(10, 35, 98, 43))
        self.assertEqual(caption_locations([[left, continuation, unrelated]], {key})[key], [(0, left)])
        locations = caption_locations([[left, continuation], [left, continuation]], {key})
        self.assertEqual(len(locations[key]), 2)

    def test_table_source_requires_caption_and_rows(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((30, 40), "Table 1. Final observations.")
            page.insert_text((30, 70), "Exposure group 123.5")
            page.insert_text((30, 90), "Control group 721.4")
            _, sources, _ = article_sources(JATS_TABLE, pdf.tobytes())
            self.assertEqual(sources["tables"][0]["status"], "pdf_attested")
            page.add_redact_annot(pymupdf.Rect(20, 53, 230, 105))
            page.apply_redactions()
            _, sources, _ = article_sources(JATS_TABLE, pdf.tobytes())
            self.assertEqual(sources["tables"][0]["status"], "uncovered")

    def test_table_witness_excludes_rows_above_caption_and_below_next_caption(self):
        other = (b'<table-wrap><label>Table 2</label><caption>Unrelated results.</caption>'
                 b'<table><tr><td>Unrelated value</td></tr></table></table-wrap>')
        data = JATS_TABLE.encode().replace(b"</body>", other + b"</body>")
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((30, 40), "Exposure group 123.5")
            page.insert_text((30, 60), "Control group 721.4")
            page.insert_text((30, 90), "Table 1. Final observations.")
            page.insert_text((30, 115), "Table 2. Unrelated results.")
            page.insert_text((30, 140), "Exposure group 123.5")
            page.insert_text((30, 160), "Control group 721.4")
            _, sources, _ = article_sources(data, pdf.tobytes())
        self.assertEqual(sources["tables"][0]["status"], "uncovered")
        self.assertEqual(sources["tables"][0]["pdf_row_witnesses"], 0)

    def test_native_rows_and_mutations(self):
        evidence = structure(JATS_TABLE)
        node = next(table["node"] for table in evidence["tables"] if table["tag"] == "table")
        sources = [{"node": node, "status": "pdf_attested"}]

        def review(body):
            return check_tables(spine(body), evidence, sources)[node]

        self.assertEqual(review(TABLE)["status"], "native_structure_match")
        changes = review(TABLE.replace('colspan="2"', 'colspan="1"')
                         .replace("123.5", "12.35").replace("<th ", "<td ").replace("</th>", "</td>"))
        self.assertEqual(changes["status"], "native_structure_mismatch")
        self.assertEqual(changes["native_cell_changes"],
                         {"text": 1, "numeric_token_sequence": 1, "colspan": 1, "tag": 1})
        flattened = review("<p>Measurement summary</p><p>Exposure group 123.5</p>"
                           "<p>Control group 721.4</p>")
        self.assertEqual(flattened["status"], "no_native_table")
        self.assertEqual(flattened["selectable_row_witnesses"], 3)
        unrelated = review('<table id="t"><tr><td>Completely unrelated</td></tr></table>')
        self.assertEqual(unrelated["status"], "unresolved_native_mapping")

    def test_row_witness_requires_exact_boundaries_and_nonrepeated_source(self):
        row = {"cells": [{"text": "Group A"}, {"text": "123.5"}]}
        self.assertEqual(row_witnesses([row], [" Group A 123.52 "]), 0)
        self.assertEqual(row_witnesses([row, row], [" Group A 123.5 "]), 0)
        self.assertEqual(row_witnesses([row], [" Group A 123.5 Group A 123.5 "], unique=True), 0)

    def test_guarded_embedded_pixels_match_only_readable_unique_asset(self):
        image = Image.new("RGB", (70, 48), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((5, 5, 60, 30), fill="darkblue")
        draw.ellipse((19, 15, 49, 40), fill="gold")
        _, sources, references = article_sources(JATS_FIGURE, pdf_with_figure(image))
        source = sources["figures"][0]
        self.assertTrue(source["guarded_embedded_raster"])
        self.assertEqual(references[0][2].digest, raster(image).digest)
        body = '<img src="figure.png"/>'
        result, _ = check_figures(spine(body, {"figure.png": png(image)}), references)
        self.assertEqual(result[source["node"]]["status"], "exact_embedded_raster")
        duplicate, _ = check_figures(spine(body * 2, {"figure.png": png(image)}), references)
        self.assertEqual(duplicate[source["node"]]["status"], "ambiguous")
        missing, _ = check_figures(spine(body), references)
        self.assertEqual(missing[source["node"]]["status"], "no_plausible_raster")
        for pdf in (pdf_with_figure(image, overlay=True), pdf_with_figure(image, rotate=180),
                    pdf_with_figure(image.convert("RGBA").rotate(16))):
            with self.subTest(pdf_size=len(pdf)):
                _, sources, _ = article_sources(JATS_FIGURE, pdf)
                self.assertFalse(sources["figures"][0].get("guarded_embedded_raster", False))
