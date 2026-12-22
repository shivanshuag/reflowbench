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
