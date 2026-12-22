import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.reflow_controls import MATH, run_controls, score_placements, write_epub


class ReflowControlsTest(unittest.TestCase):
    def test_synthetic_positive_and_damage_pairs(self):
        report = run_controls()
        for row in report["checks"]:
            with self.subTest(control=row["name"]):
                self.assertEqual(row["observed"], row["expected"])
        self.assertTrue(report["passed"])

    def test_objective_math_controls(self):
        legacy_checks = run_controls()["checks"]
        checks = run_controls(objective_math=True)["checks"]
        self.assertEqual(checks[:len(legacy_checks)], legacy_checks)
        added = checks[len(legacy_checks):]
        self.assertEqual(len(added), 13)
        for row in added:
            with self.subTest(control=row["name"]):
                self.assertEqual(row["observed"], row["expected"])

    def test_adjacent_equations_use_native_element_boundaries(self):
        prefix, suffix = "These measurements produced ", " in the final experiment."
        first, second, changed = [MATH.format(f"<mi>{char}</mi>") for char in "xyz"]
        graph = {"nodes": [
            {"id": "p", "kind": "paragraph", "text": prefix + "xy" + suffix},
            *({"id": char, "kind": "inline-math", "anchor": "p", "text": char,
               "offset": len(prefix) + index, "end": len(prefix) + index + 1, "mathml": math}
              for index, (char, math) in enumerate(zip("xy", (first, second)))),
        ]}
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "math.epub"
            write_epub(epub, f"<p>{prefix}{first}{changed}{suffix}</p>")
            result = score_placements(epub, graph, objective=True)
            self.assertEqual(result["x"], {"placement": True, "coverage": True, "structure": True})
            self.assertEqual(result["y"], {"placement": True, "coverage": False, "structure": False})
            write_epub(epub, f"<p>{prefix}xy{suffix}</p>")
            self.assertTrue(all(row["placement"] is None for row in score_placements(epub, graph, objective=True).values()))

    def test_adjacent_text_equations_use_balanced_top_level_commas(self):
        prefix, suffix = "These measurements produced ", " in the final experiment."
        literals = ("f(x,y),", "g(z),", "h(t)")
        graph = {"nodes": [
            {"id": "p", "kind": "paragraph", "text": prefix + " ".join(literals) + suffix},
        ]}
        offset = len(prefix)
        for i, literal in enumerate(literals):
            graph["nodes"].append({"id": str(i), "kind": "inline-math", "anchor": "p",
                                   "text": literal, "offset": offset, "end": offset + len(literal),
                                   "mathml": MATH.format(f"<mtext>{literal}</mtext>")})
            offset += len(literal) + 1
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "math.epub"
            for rendering, expected in (
                ("f(x,y), g(z), h(t)", [True] * 3),
                ("f(x,y), q(z), h(t)", [True, False, True]),
                ("f(x,y) g(z), h(t)", [None] * 3),
                ("f(x,y, g(z), h(t)", [None] * 3),
            ):
                with self.subTest(rendering=rendering):
                    write_epub(epub, f"<p>{prefix}{rendering}{suffix}</p>")
                    rows = score_placements(epub, graph, objective=True)
                    self.assertEqual([row["structure"] for row in rows.values()], expected)

    def test_repeated_source_paragraphs_require_full_output_multiplicity(self):
        prefix, suffix = "These measurements produced ", " in the final experiment."
        native = MATH.format("<mi>x</mi>")
        graph = {"nodes": [
            {"id": f"p{i}", "kind": "paragraph", "text": prefix + "x" + suffix} for i in range(2)
        ] + [
            {"id": f"e{i}", "kind": "inline-math", "anchor": f"p{i}", "text": "x",
             "offset": len(prefix), "end": len(prefix) + 1,
             "mathml": native.replace("<math ", f'<math id="m{i}" ')} for i in range(2)
        ]}
        paragraph = f"<p>{prefix}{native}{suffix}</p>"
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "math.epub"
            for count in (1, 2, 3):
                with self.subTest(output_count=count):
                    write_epub(epub, paragraph * count)
                    rows = score_placements(epub, graph, objective=True).values()
                    self.assertEqual([row["structure"] for row in rows], [True if count == 2 else None] * 2)
            write_epub(epub, paragraph + paragraph.replace(native, "y"))
            rows = score_placements(epub, graph, objective=True).values()
            self.assertEqual([row["structure"] for row in rows], [None, None])

    def test_flattened_rows_require_independent_headers_and_row_keys(self):
        def cell(text, role="cell"):
            return {"text": text, "role": role, "rowspan": 1, "colspan": 1}

        caption = "Table 1. Recorded maximum at x."
        doi = "https://doi.org/10.1371/example"
        graph = {"nodes": [
            {"id": "t", "kind": "table", "captions": ["c"], "rows": [
                [cell(text, "column-header") for text in ("Row", "Start", "End")],
                [cell("A"), cell("x2"), cell("8")],
                [cell("B"), cell("4"), cell("6")],
            ]},
            {"id": "c", "kind": "caption", "text": caption + "\n" + doi},
            {"id": "in-caption", "kind": "inline-math", "anchor": "c", "text": "x",
             "offset": caption.index("x."), "end": caption.index("x.") + 1,
             "mathml": MATH.format("<mi>x</mi>")},
            {"id": "in-table", "kind": "inline-math", "anchor": "t", "text": "x2", "offset": 0,
             "end": 2, "cell": {"row": 1, "col": 1, "offset": 0, "end": 2},
             "mathml": MATH.format("<msup><mi>x</mi><mn>2</mn></msup>")},
        ]}
        rendered = f"<p>{caption} Row</p><p>Start End</p><p>A x<sup>2</sup> 8 B 4 6</p><p>{doi}</p>"
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "math.epub"
            for markup, expected in (
                (rendered, (True, True)),
                (rendered.replace("8 B", "8</p><p>B"), (True, True)),
                (rendered.replace("sup", "sub"), (True, False)),
                (rendered.replace("A x<sup>2</sup> 8", "A 8 x<sup>2</sup>"), (True, False)),
                (rendered.replace("A x<sup>2</sup> 8", "A 8"), (True, None)),
                (rendered.replace("x<sup>2</sup>", "<span hidden='hidden'>x2</span>"), (True, None)),
                (rendered.replace("Start End", "End Start"), (True, None)),
                (rendered.replace("<p>Start End", "<p hidden='hidden'>Start End"), (None, None)),
                (rendered.replace(" B 4 6", " A 4 6"), (True, None)),
                (rendered.replace("at x.", "at y."), (False, True)),
                (rendered.replace("<p>Start End</p>", "<p>Elsewhere Start End</p>"), (True, True)),
                (rendered + f"<p>{doi}</p>", (None, None)),
                (f"<p>{caption} Row</p>" + rendered, (None, None)),
            ):
                with self.subTest(markup=markup):
                    write_epub(epub, markup)
                    rows = score_placements(epub, graph, objective=True)
                    self.assertEqual(tuple(row["structure"] for row in rows.values()), expected)

            graph["nodes"][0]["rows"].append([cell("C"), cell("7")])
            write_epub(epub, rendered)
            rows = score_placements(epub, graph, objective=True)
            self.assertEqual(tuple(row["structure"] for row in rows.values()), (True, None))

    def test_adjacent_caption_math_uses_a_terminal_mathml_text_word(self):
        prefix = "Figure 1. Computed parameters at "
        caption = prefix + "B=1 for t∈[0,1]."
        left = "B=1 for"
        start = len(prefix)
        right = start + len(left) + 1
        graph = {"nodes": [
            {"id": "c", "kind": "caption", "text": caption},
            {"id": "left", "kind": "inline-math", "anchor": "c", "text": left,
             "offset": start, "end": start + len(left),
             "mathml": MATH.format("<mrow><mi>B</mi><mo>=</mo><mn>1</mn><mtext>for</mtext></mrow>")},
            {"id": "right", "kind": "inline-math", "anchor": "c", "text": "t∈[0,1]",
             "offset": right, "end": len(caption) - 1,
             "mathml": MATH.format("<mrow><mi>t</mi><mo>∈</mo><mo>[</mo><mn>0</mn>"
                                   "<mo>,</mo><mn>1</mn><mo>]</mo></mrow>")},
        ]}
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "math.epub"
            for suffix, expected in (
                ("B=1 for t∈[0,1].", (True, True)),
                ("B=2 <em>for</em><br/> q∈[0,1].", (False, False)),
                ("B=1 for for t∈[0,1].", (None, None)),
                ("B=1 fort∈[0,1].", (None, None)),
            ):
                with self.subTest(suffix=suffix):
                    write_epub(epub, f"<figcaption>{prefix}{suffix}</figcaption>")
                    rows = score_placements(epub, graph, objective=True)
                    self.assertEqual(tuple(row["structure"] for row in rows.values()), expected)

    def test_caption_math_ignores_only_unreferenced_separate_doi_line(self):
        prefix, suffix = "Figure 1. Local maximum at ", " in the observed series."
        caption, doi = prefix + "x" + suffix, "https://doi.org/10.1371/example"
        formula = MATH.format("<mi>x</mi>")
        graph = {"nodes": [
            {"id": "c", "kind": "caption", "text": caption + "\n" + doi},
            {"id": "e", "kind": "inline-math", "anchor": "c", "text": "x", "offset": len(prefix),
             "end": len(prefix) + 1, "mathml": formula},
        ]}
        short = f"<figcaption>{caption}</figcaption>"
        full = f"<figcaption>{caption}<br/>{doi}</figcaption>"
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "math.epub"
            scenarios = (
                (short + f'<p><a href="{doi}">{doi}</a></p>', True),
                (short, True),
                (full, True),
                (f"<figcaption>{prefix}y{suffix}</figcaption>", False),
                (short + full, None),
                (short + short, None),
            )
            for markup, expected in scenarios:
                with self.subTest(markup=markup):
                    write_epub(epub, markup)
                    self.assertIs(score_placements(epub, graph, objective=True)["e"]["structure"], expected)
            write_epub(epub, short)
            self.assertIsNone(score_placements(epub, graph)["e"]["structure"])
            graph["nodes"][0]["text"] = caption + " " + doi
            self.assertIsNone(score_placements(epub, graph, objective=True)["e"]["structure"])
            graph["nodes"][0]["text"] = caption + "\n" + doi
            offset = len(caption) + 1 + doi.index("example")
            graph["nodes"].append({"id": "d", "kind": "inline-math", "anchor": "c",
                                   "text": "example", "offset": offset, "end": offset + len("example"),
                                   "mathml": MATH.format("<mi>example</mi>")})
            rows = score_placements(epub, graph, objective=True)
            self.assertEqual([row["structure"] for row in rows.values()], [None, None])

    def test_formula_at_caption_end_has_one_match_when_doi_stays_in_element(self):
        prefix = "Figure 1. The chosen parameter is "
        doi, wrong = "https://doi.org/10.1371/real", "https://doi.org/10.1371/wrong"
        graph = {"nodes": [
            {"id": "c", "kind": "caption", "text": prefix + "x\n" + doi},
            {"id": "e", "kind": "inline-math", "anchor": "c", "text": "x", "offset": len(prefix),
             "end": len(prefix) + 1, "mathml": MATH.format("<mi>x</mi>")},
        ]}
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "math.epub"
            for markup, expected in (
                (f"x<br/>{doi}", True), (f"x<br/>{wrong}", True),
                (f"y<br/>{wrong}", False), (f"x {wrong}", None),
            ):
                with self.subTest(markup=markup):
                    write_epub(epub, f"<figcaption>{prefix}{markup}</figcaption>")
                    self.assertIs(score_placements(epub, graph, objective=True)["e"]["structure"], expected)

    def test_card_values_keep_column_identity_and_script_markup(self):
        def cell(text, role="cell"):
            return {"text": text, "role": role, "rowspan": 1, "colspan": 1}

        graph = {"nodes": [
            {"id": "t", "kind": "table", "rows": [
                [cell(text, "column-header") for text in ("Series", "Start", "End")],
                [cell("A", "row-header"), cell("x2"), cell("8")],
                [cell("B", "row-header"), cell("4"), cell("6")],
            ]},
            {"id": "e", "kind": "inline-math", "anchor": "t", "text": "x2", "offset": 0, "end": 2,
             "cell": {"row": 1, "col": 1, "offset": 0, "end": 2},
             "mathml": MATH.format("<msup><mi>x</mi><mn>2</mn></msup>")},
        ]}
        html = ("<section id='t'><div><p><b>Start:</b>A · x<sup>2</sup></p><p><b>End:</b>8</p></div>"
                "<div><p><b>Start:</b>B · 4</p><p><b>End:</b>6</p></div></section>")
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "math.epub"
            for markup, expected in (
                (html, True), (html.replace("sup", "sub"), False),
                (html.replace("Start:", "End:", 1), None),
            ):
                write_epub(epub, markup)
                self.assertIs(score_placements(epub, graph, objective=True)["e"]["structure"], expected)

    def test_linear_table_uses_unique_cell_boundaries_and_preserves_script_markup(self):
        def cell(text, role="cell"):
            return {"text": text, "role": role, "rowspan": 1, "colspan": 1}

        caption, doi = "Table 1. Experiment outcomes.", "https://doi.org/10.1371/example"
        graph = {"nodes": [
            {"id": "t", "kind": "table", "captions": ["c"], "rows": [
                [cell(text, "column-header") for text in ("Series", "Outcome")],
                [cell("A"), cell("x2")],
            ]},
            {"id": "c", "kind": "caption", "text": caption + "\n" + doi, "links": [{"href": doi}]},
            {"id": "e", "kind": "inline-math", "anchor": "t", "text": "x2", "offset": 0, "end": 2,
             "cell": {"row": 1, "col": 1, "offset": 0, "end": 2},
             "mathml": MATH.format("<msup><mi>x</mi><mn>2</mn></msup>")},
        ]}
        html = f"<p>{caption}</p><p>Series</p><p>Outcome</p><p>A</p><p>x<sup>2</sup></p><p>{doi}</p>"
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "math.epub"
            for markup, expected in (
                (html, (True, True, True)),
                (html.replace("sup", "sub"), (True, True, False)),
                (html.replace("x<sup>", "y<sup>"), (True, False, False)),
                (html.replace("<p>A</p>", ""), (None, None, None)),
                (html + f"<p>{doi}</p>", (None, None, None)),
            ):
                with self.subTest(markup=markup):
                    write_epub(epub, markup)
                    row = score_placements(epub, graph, objective=True)["e"]
                    self.assertEqual(tuple(row[axis] for axis in ("placement", "coverage", "structure")), expected)
            write_epub(epub, html)
            self.assertIsNone(score_placements(epub, graph)["e"]["placement"])

    def test_table_divider_does_not_shift_math_cell_coordinates(self):
        def cell(text, role="cell", width=1):
            return {"text": text, "role": role, "rowspan": 1, "colspan": width}

        graph = {"nodes": [
            {"id": "t", "kind": "table", "rows": [
                [cell("First series", "column-header", 2)],
                [cell("A"), cell("9")],
                [cell("Second series", "column-header", 2)],
                [cell("A"), cell("x2")],
            ]},
            {"id": "e", "kind": "inline-math", "anchor": "t", "text": "x2", "offset": 0, "end": 2,
             "cell": {"row": 3, "col": 1, "offset": 0, "end": 2},
             "mathml": MATH.format("<msup><mi>x</mi><mn>2</mn></msup>")},
        ]}
        html = ("<table id='t'><tr><td>A</td><td>9</td></tr>"
                "<tr><th>Second series</th><th></th></tr>"
                "<tr><td>A</td><td>x<sup>2</sup></td></tr></table>")
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "math.epub"
            write_epub(epub, html)
            self.assertIs(score_placements(epub, graph, objective=True)["e"]["structure"], True)
            write_epub(epub, html.replace("sup", "sub"))
            self.assertIs(score_placements(epub, graph, objective=True)["e"]["structure"], False)

    def test_merged_header_retains_notation_but_fails_cell_placement(self):
        def cell(text, role="cell", width=1):
            return {"text": text, "role": role, "rowspan": 1, "colspan": width}

        graph = {"nodes": [
            {"id": "t", "kind": "table", "rows": [
                [cell("a", "column-header", 2)],
                [cell("b", "column-header"), cell("c", "column-header")],
                [cell("7"), cell("9")],
            ]},
            *({"id": char, "kind": "inline-math", "anchor": "t", "text": char, "offset": 0, "end": 1,
               "cell": {"row": i, "col": 0, "offset": 0, "end": 1},
               "mathml": MATH.format(f"<mi>{char}</mi>")} for i, char in enumerate("ab")),
        ]}
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "math.epub"
            write_epub(epub, "<table id='t'><tr><th>a <i>b</i></th><th>c</th></tr>"
                       "<tr><td>7</td><td>9</td></tr></table>")
            rows = score_placements(epub, graph, objective=True)
            self.assertEqual(rows, dict.fromkeys("ab", {"placement": False, "coverage": True, "structure": True}))
            write_epub(epub, "<table id='t'><tr><th>b</th><th>c</th></tr>"
                       "<tr><td>a</td><td>9</td></tr></table>")
            rows = score_placements(epub, graph, objective=True)
            self.assertIs(rows["a"]["coverage"], None)
            self.assertIs(rows["b"]["placement"], True)

    def test_synthetic_results_match_published_report(self):
        report_path = Path(__file__).resolve().parents[1] / "docs" / "reflow-controls.json"
        published = json.loads(report_path.read_text())
        expected = [row for row in published["checks"] if row["evidence"] == "synthetic"]
        self.assertEqual(run_controls()["checks"], expected)
        self.assertTrue(published["passed"])


if __name__ == "__main__":
    unittest.main()
