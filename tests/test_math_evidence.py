from hashlib import sha256

import unittest

from reflowbench.math_evidence import build_evidence


DOI = "10.1371/journal.pone.0123456"
GRID = """
<mtable>
  <mtr><mtd><mi>a</mi></mtd><mtd><mi>b</mi></mtd></mtr>
  <mtr><mtd><mi>c</mi></mtd><mtd><mi>d</mi></mtd></mtr>
</mtable>
"""
EXPR = "<mfrac><msubsup><mi>x</mi><mn>1</mn><mn>2</mn></msubsup>" + GRID + "</mfrac>"


def article(expression, *, graphic=True, href="formula.eps", context="table-wrap"):
    math = f'<math xmlns="http://www.w3.org/1998/Math/MathML">{expression}</math>' if expression else ""
    image = f'<graphic xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="{href}"/>' if graphic else ""
    tag = "disp-formula" if context == "fig" else "inline-formula"
    source = f"""
<article><front><article-meta><article-id pub-id-type="doi">{DOI}</article-id></article-meta></front>
<body><sec><{context}><caption><p><{tag} id="f"><alternatives>{image}{math}</alternatives>
</{tag}></p></caption></{context}></sec></body></article>
""".encode()
    obligations = {"figure": 1, "display-math": 1} if context == "fig" else {"table": 1, "inline-math": 1}
    return source, {
        "candidate_id": "example",
        "doi": DOI,
        "jats_sha256": sha256(source).hexdigest(),
        "obligations": obligations,
        "nested_math_obligations": 1,
    }


class MathEvidenceTests(unittest.TestCase):
    def test_formula_context_and_alternatives(self):
        evidence, summary = build_evidence(*article(EXPR))
        formula, = evidence["formulas"]
        assert formula["source"]["id"] == "f"
        assert formula["type"] == "inline-math"
        assert formula["context"] == [
            {"type": "table", "source": {"path": "/article/body[1]/sec[1]/table-wrap[1]", "id": None}}
        ]
        assert formula["flags"] == ["alternate-representations"]
        assert formula["graphics"] == [{"tag": "graphic", "href": "formula.eps"}]
        assert formula["mathml"][0]["layout_grid_row_cell_counts"] == [[2, 2]]
        assert formula["status"] == "review-required"
        assert summary["mathml_obligations"] == summary["graphic_reference_obligations"] == 1
        assert summary["fractions"] == summary["mathml_tables"] == 1
        assert "formula.eps" not in repr(summary)


    def test_markup_changes_are_detected(self):
        mutations = [
            EXPR.replace("<mi>b</mi>", "<mi>c</mi>", 1).replace(
                "<mtr><mtd><mi>c</mi>", "<mtr><mtd><mi>b</mi>", 1
            ),  # transpose
            EXPR.replace("<mi>a</mi>", "<mi>z</mi>"),
            EXPR.replace(GRID, "<mtable>" + "\n".join(reversed(GRID.strip().splitlines()[1:-1])) + "</mtable>"),
            EXPR.replace("<mtd><mi>a</mi></mtd><mtd><mi>b</mi></mtd>",
                         "<mtd><mi>b</mi></mtd><mtd><mi>a</mi></mtd>"),
            EXPR.replace("<mn>1</mn><mn>2</mn>", "<mn>2</mn><mn>1</mn>"),
            EXPR.replace("<mfrac>", '<mfrac linethickness="0">'),
            "<munderover><mo>∑</mo><mi>a</mi><mi>b</mi></munderover>",
        ]
        baseline, _ = build_evidence(*article(EXPR))
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                changed, _ = build_evidence(*article(mutation))
                self.assertNotEqual(
                    baseline["formulas"][0]["mathml"][0]["markup_sha256"],
                    changed["formulas"][0]["mathml"][0]["markup_sha256"],
                )


    def test_graphic_only_in_figure_and_unsupported_mathml(self):
        evidence, _ = build_evidence(*article("", context="fig"))
        formula, = evidence["formulas"]
        assert formula["flags"] == ["graphic-only"]
        assert formula["type"] == "display-math"
        assert formula["context"][0]["type"] == "figure"
        evidence, _ = build_evidence(*article("<unknown/>", graphic=False))
        formula, = evidence["formulas"]
        assert formula["flags"] == ["unsupported-markup"]
        assert "unknown" in formula["unsupported_tags"][0]


    def test_empty_reference_is_flagged(self):
        evidence, summary = build_evidence(*article("", href=""))
        self.assertIn("missing-graphic-reference", evidence["formulas"][0]["flags"])
        self.assertEqual(summary["graphic_reference_obligations"], 0)

    def test_pins_and_counts_are_required(self):
        source, pilot = article(EXPR)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            build_evidence(source + b" ", pilot)
        with self.assertRaisesRegex(ValueError, "counts"):
            build_evidence(source, {**pilot, "nested_math_obligations": 0})
