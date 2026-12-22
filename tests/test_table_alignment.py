import unittest

from scripts import jats_structure, table_alignment as alignment
from tests.test_fresh_structure import spine


DATA = (
    '<tr><td>Exposure group</td><td>123.5</td></tr>',
    '<tr><td>Control group</td><td>721.4</td></tr>',
    '<tr><td>Follow-up group</td><td>112.8</td></tr>',
)
HEADER = '<thead><tr><th scope="col">Trial arm</th><th>Result</th></tr></thead>'
SOURCE = f'<table>{HEADER}<tbody>{"".join(DATA)}</tbody></table>'
NATIVE = f'<table><tbody><tr><td>Group and result</td></tr>{"".join(DATA)}</tbody></table>'
WRAPPER = '<table-wrap><label>Table 1</label><caption>Trial results.</caption>{}</table-wrap>'


class TableAlignmentTest(unittest.TestCase):
    def align(self, body, source=WRAPPER.format(SOURCE)):
        structure = jats_structure.structure(f"<article><body>{source}</body></article>")
        tables = [table for table in structure["tables"] if table["tag"] == "table"]
        node = str(tables[0]["node"])
        prior = {node: {"status": alignment.UNRESOLVED}}
        other_nodes = [str(table["node"]) for table in tables[1:]]
        prior.update((other, {"status": "native_structure_match"}) for other in other_nodes)
        result = alignment.align_tables(spine(body), structure, prior)
        self.assertEqual(set(result), {node})
        return result[node]

    def test_distinct_ordered_rows_and_numeric_caption(self):
        first = "<tr><td>Table 1 Trial results.</td></tr>"
        result = self.align(NATIVE.replace("<tbody>", "<tbody>" + first))
        self.assertEqual(result["status"], alignment.PAIRED)
        self.assertEqual(result["anchor_rows"], [[2, 3], [3, 4], [4, 5]])
        self.assertEqual(result["caption_row"], 1)
        self.assertEqual(result["changes"]["source_cells"], 8)
        self.assertEqual(result["changes"]["native_cells"], 8)
        self.assertEqual(result["content_intervals"], [{"source_rows": [1], "native_rows": [2]}])

    def test_header_semantics_are_reported_separately(self):
        source = SOURCE.replace("<td>Exposure group</td>", '<th scope="row">Exposure group</th>')
        result = self.align(NATIVE, WRAPPER.format(source))
        self.assertEqual(result["status"], alignment.PAIRED)
        self.assertEqual(result["changes"]["anchor_structure_differences"], {"tag": 1, "scope": 1})

    def test_competing_native_tables_including_duplicates(self):
        for rival in (NATIVE, NATIVE.replace("112.8", "112.9"),
                      NATIVE.replace("<td>Exposure group", '<td colspan="2">Exposure group')):
            with self.subTest(rival=rival):
                self.assertEqual(self.align(NATIVE + rival)["reason"], "competing_table")

    def test_competing_source_table_even_if_already_decided(self):
        self.assertEqual(self.align(NATIVE, WRAPPER.format(SOURCE) + SOURCE)["reason"],
                         "competing_table")

    def test_unrelated_table_and_no_native_table(self):
        for native in ("", "<table><tr><td>Unrelated table</td><td>42</td></tr></table>"):
            with self.subTest(native=native):
                self.assertEqual(self.align(native)["reason"], "insufficient_exact_row_overlap")

    def test_missing_and_changed_numeric_content_do_not_pair(self):
        for native in (NATIVE.replace(DATA[2], ""), NATIVE.replace("112.8", "112.9"),
                       NATIVE.replace("112.8", "&lt;112.8"), NATIVE.replace("112.8", "١١٢.٨"),
                       NATIVE.replace("112.8", "112.8 0"), NATIVE.replace("112.8", "")):
            with self.subTest(native=native):
                # A longer table keeps the majority threshold met after the change.
                extra = "<tr><td>Validation group</td><td>231.9</td></tr>"
                result = self.align(native.replace("</tbody>", extra + "</tbody>"),
                                    WRAPPER.format(SOURCE.replace("</tbody>", extra + "</tbody>")))
                self.assertEqual(result["reason"], "numeric_cell_profile_differs")

    def test_anchor_requires_original_spans_and_row_order(self):
        mismatched = NATIVE.replace("<td>Exposure", '<td colspan="2">Exposure')
        reordered = NATIVE.replace("".join(DATA), "".join(reversed(DATA)))
        for native in (mismatched, reordered):
            with self.subTest(native=native):
                self.assertEqual(self.align(native)["reason"], "insufficient_ordered_unique_rows")

    def test_exact_alternative_has_precedence(self):
        self.assertEqual(self.align(NATIVE + SOURCE)["reason"], "exact_anchor_requires_original_review")
        self.assertEqual(self.align(NATIVE + SOURCE + SOURCE)["reason"], "exact_anchor_requires_original_review")
        captioned = NATIVE.replace("<table>", "<table><caption>Trial results.</caption>")
        self.assertEqual(self.align(NATIVE + captioned)["reason"], "exact_anchor_requires_original_review")

    def test_native_table_exactly_claimed_by_another_source(self):
        other = '<table id="other"><tr><td>Different source</td><td>99</td></tr></table>'
        claimed = NATIVE.replace("<table>", '<table id="other">')
        self.assertEqual(self.align(claimed, WRAPPER.format(SOURCE) + other)["reason"],
                         "native_table_has_exact_claim")

    def test_repeated_rows_are_not_unique_anchors(self):
        native = NATIVE.replace(DATA[0], DATA[0] * 2)
        self.assertEqual(self.align(native)["reason"], "insufficient_ordered_unique_rows")


if __name__ == "__main__":
    unittest.main()
