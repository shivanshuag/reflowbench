import unittest

from PIL import Image
import pymupdf

from scripts.book_structure import (
    BookHTML, check_tables, corroborate, figure_references, pdf_witnesses, rows, source_keys,
)
from scripts.fresh_structure import check_figures
from tests.test_fresh_structure import png, spine


TABLE = """<table><caption>Final measurements</caption><thead>
<tr><th colspan="2">Measurement summary</th></tr></thead><tbody>
<tr><td>Exposure group</td><td>123.5</td></tr>
<tr><td>Control group</td><td>721.4</td></tr>
<tr><td>Combined group</td><td>844.9</td></tr></tbody></table>"""


def parse(html, tag):
    parser = BookHTML()
    parser.feed(html)
    parser.close()
    return list(parser.root.iter(tag))


class BookStructureTest(unittest.TestCase):
    def setUp(self):
        self.elements = parse(TABLE, "table")
        self.tables = [list(rows(table)) for table in self.elements]
        self.keys = source_keys(self.tables)

    def assess_pdf(self, page_lines):
        with pymupdf.open() as document:
            for lines in page_lines:
                page = document.new_page()
                for index, line in enumerate(lines, 1):
                    page.insert_text((35, index * 24), line)
            witnesses = pdf_witnesses(document, self.keys)
        return corroborate(self.tables[0], self.keys[0], witnesses)

    def assess_epub(self, markup, *, reference=TABLE):
        elements = parse(reference, "table")
        tables = [list(rows(table)) for table in elements]
        sources = [{"id": "table-1", "status": "pdf_attested"}]
        return check_tables(spine(markup), elements, tables, sources, source_keys(tables))["tables"]["table-1"]

    def test_pdf_requires_unique_rows_on_one_page(self):
        first, second = "Exposure group 123.5", "Control group 721.4"
        result = self.assess_pdf([(first, second)])
        self.assertEqual(result["status"], "pdf_attested")
        self.assertEqual(result["row_witnesses"], [{"page": 1, "rows": [2, 3]}])
        for pages in [[("Final measurements", "Measurement summary")],
                      [(first,), (second,)], [(first, second), (second,)],
                      [(first + "1", second)]]:
            with self.subTest(pages=pages):
                self.assertEqual(self.assess_pdf(pages)["status"], "uncovered")

    def test_native_shape_and_cell_text_are_compared_independently(self):
        matched = self.assess_epub(TABLE)
        self.assertEqual(matched["status"], "native_structure_match")
        self.assertTrue(matched["shape_matches"])
        self.assertTrue(matched["cell_text_matches"])
        altered = self.assess_epub(TABLE.replace('colspan="2"', 'colspan="1"'))
        self.assertEqual(altered["status"], "native_structure_mismatch")
        self.assertFalse(altered["shape_matches"])
        self.assertTrue(altered["cell_text_matches"])
        altered = self.assess_epub(TABLE.replace("844.9", "84.49"))
        self.assertTrue(altered["shape_matches"])
        self.assertFalse(altered["cell_text_matches"])
        self.assertEqual(altered["changes"], {"text": 1, "numeric_token_sequence": 1})
        self.assertEqual(altered["numeric_comparison"]["unassessed_cells"], 0)

    def test_implied_list_numbering_is_separate_from_raw_text_changes(self):
        marked = TABLE.replace("844.9", '<ol start="7"><li>844.9</li></ol>')
        flat = TABLE.replace("844.9", "7. 844.9")
        for reference, actual in ((marked, flat), (flat, marked)):
            with self.subTest(reference=reference):
                result = self.assess_epub(actual, reference=reference)
                self.assertEqual(result["changes"], {"text": 1})
                self.assertFalse(result["cell_text_matches"])
                self.assertTrue(result["shape_matches"])
                self.assertEqual(result["numeric_comparison"], {
                    "compared_cells": 6,
                    "unassessed_cells": 1,
                    "unassessed_reasons": {"possible_generated_list_numbering": 1},
                })

    def test_image_cell_leaves_numeric_contents_unassessed(self):
        actual = TABLE.replace("844.9", '<img src="value.png" alt="84.49"/>')
        result = self.assess_epub(actual)
        self.assertEqual(result["changes"], {"text": 1})
        self.assertEqual(result["numeric_comparison"]["unassessed_reasons"], {"unsupported_cell_content": 1})

    def test_headings_and_captions_cannot_map_a_native_table(self):
        heading = self.assess_epub("<h2>Exposure group 123.5</h2><h3>Control group 721.4</h3>")
        self.assertEqual(heading["status"], "no_native_table")
        self.assertEqual(heading["selectable_rows"], [])
        caption = self.assess_epub("<table><caption>Exposure group 123.5 Control group 721.4</caption>"
                                   "<tr><td><h2>Combined group 844.9</h2></td></tr></table>")
        self.assertEqual(caption["status"], "unresolved_native_mapping")
        self.assertEqual(caption["selectable_rows"], [])
        flattened = self.assess_epub("<article><p>Exposure group 123.5</p><p>Control group 721.4</p></article>")
        self.assertEqual(flattened["status"], "no_native_table")
        self.assertEqual(flattened["selectable_rows"], [2, 3])

    def test_duplicate_native_tables_remain_unresolved(self):
        match = self.assess_epub(TABLE * 2)
        self.assertEqual(match["status"], "unresolved_native_mapping")
        self.assertEqual(match["native_candidate_count"], 2)

    def test_missing_row_does_not_become_shifted_numeric_changes(self):
        trimmed = TABLE.replace("<tr><td>Exposure group</td><td>123.5</td></tr>", "")
        result = self.assess_epub(trimmed)
        self.assertEqual(result["status"], "native_structure_mismatch")
        self.assertEqual(result["changes"], {"row_count": 1})
        self.assertEqual(result["alignment"]["unaligned_source_rows"], 1)
        self.assertEqual(result["alignment"]["uncompared_source_cells"], 2)
        self.assertEqual(result["alignment"]["uncompared_native_cells"], 0)

    def test_book_figure_uses_pdf_raster_without_resolving_remote_asset(self):
        data = png(Image.new("RGB", (120, 80), (163, 156, 43)))
        markup = '<figure><img src="https://example.com/sample.png" width="120" height="80">'
        caption = "<figcaption>Figure 3.1. A useful illustration.</figcaption></figure>"
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_image(pymupdf.Rect(30, 30, 150, 110), stream=data)
            page.insert_text((30, 129), "Figure 3.1. A useful illustration.")
            records, references = figure_references(document, parse(markup + caption, "figure"))
            self.assertEqual(records[0]["status"], "pdf_crop_proposed")
            self.assertEqual(records[0]["html_remote_images"], 1)
            self.assertEqual(records[0]["caption_page"], 1)
            results, _ = check_figures(spine('<img src="sample.png"/>', {"sample.png": data}), references)
            self.assertEqual(results["figure-1"]["status"], "exact_embedded_raster")
            records, references = figure_references(
                document, parse(markup.replace('height="80"', 'height="120"') + caption, "figure"))
            self.assertEqual(records[0]["reason"], "pdf_raster_aspect_differs_from_html")
            self.assertEqual(references, [])
