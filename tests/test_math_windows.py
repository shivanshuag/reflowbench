from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.reflow_controls import MATH, score_placements, write_epub
from scripts.math_windows import split_paragraph, transitions


class MathWindowsTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "control.epub"
        first = MATH.format("<msub><mi>x</mi><mn>1</mn></msub>")
        second = MATH.format("<msup><mi>y</mi><mn>2</mn></msup>")
        text = "Let x₁ and y² agree."
        self.graph = {"nodes": [
            {"id": "p", "kind": "paragraph", "text": text},
            {"id": "a", "kind": "inline-math", "anchor": "p", "offset": 4, "end": 6,
             "text": "x₁", "mathml": first},
            {"id": "b", "kind": "inline-math", "anchor": "p", "offset": 11, "end": 13,
             "text": "y²", "mathml": second},
        ]}
        self.original = f"<p>Let {first} and {second} agree.</p>"
        self.split = split_paragraph(self.original)

    def score(self, html, enabled=True):
        write_epub(self.path, html)
        return score_placements(self.path, self.graph, objective=True, exact_prose_windows=enabled)

    def test_original_tokens_preserve_slot_identity_and_distinguish_script_roles(self):
        damaged = self.split.replace("msup", "msub")
        self.assertEqual(self.score(damaged, enabled=False), {
            key: dict.fromkeys(("placement", "coverage", "structure")) for key in ("a", "b")
        })
        self.score(damaged)
        self.assertEqual(transitions(self.path, self.graph, {"a", "b"})["joint"], {
            "unknown_to_passed": 1,
            "unknown_to_failed": 1,
        })
        self.assertEqual(self.score(damaged)["a"]["structure"], True)
        self.assertEqual(self.score(damaged)["b"]["structure"], False)

    def test_rejects_duplicate_contexts_and_intervening_content(self):
        for html in (
            self.split + self.split.replace("msup", "msub"),
            self.split.replace("</p><p>", "</p><h2>New section</h2><p>", 1),
            self.split.replace("</p><p>", "</p><p>Unrelated prose</p><p>", 1),
            self.split.replace("</p><p>", "</p>Unrelated text<p>", 1),
        ):
            with self.subTest(html=html):
                self.assertEqual(self.score(html), self.score(html, enabled=False))
                self.assertIsNone(self.score(html)["a"]["placement"])

    def test_rejects_repeated_source_prose_with_competing_formula_content(self):
        paragraph, first, second = self.graph["nodes"]
        self.graph["nodes"] += [
            dict(paragraph, id="q"),
            dict(first, id="c", anchor="q", mathml=second["mathml"]),
            dict(second, id="d", anchor="q", mathml=first["mathml"]),
        ]
        self.assertTrue(all(row["placement"] is None for row in self.score(self.split).values()))


class TextMathWindowsTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "control.epub"
        text = "The observed signal was x₁ and then y² at the final evaluation."
        self.paragraph = {"id": "p", "kind": "paragraph", "text": text}
        self.slots = [
            {"id": identifier, "kind": "inline-math", "anchor": "p", "text": literal,
             "offset": text.index(literal), "end": text.index(literal) + len(literal),
             "mathml": MATH.format(f"<{script}><mi>{base}</mi><mn>{number}</mn></{script}>")}
            for identifier, literal, script, base, number in
            [("a", "x₁", "msub", "x", 1), ("b", "y²", "msup", "y", 2)]
        ]
        self.graph = {"nodes": [self.paragraph, *self.slots]}
        self.html = ("<p>The observed sig-</p><p>nal was x<sub>1</sub> and then y² at the final evalua</p>"
                     "<p>tion.</p>")
        self.unknown = {key: dict.fromkeys(("placement", "coverage", "structure")) for key in ("a", "b")}

    def score(self, html, *, enabled=True):
        write_epub(self.path, html)
        return score_placements(self.path, self.graph, objective=True, text_prose_windows=enabled)

    def test_wraps_exact_prose_and_preserves_alternate_textual_notation(self):
        self.assertEqual(self.score(self.html, enabled=False), self.unknown)
        self.assertEqual(self.score(self.html), {
            key: dict.fromkeys(("placement", "coverage", "structure"), True) for key in ("a", "b")
        })
        substitutions = self.score(self.html.replace("y²", "z³"))
        self.assertEqual(substitutions["b"], {"placement": True, "coverage": False, "structure": False})
        self.assertTrue(substitutions["a"]["structure"])
        self.assertEqual(self.score(self.html.replace(" y²", ""))["b"], {
            "placement": False, "coverage": False, "structure": False,
        })

    def test_rejects_ambiguous_and_unrelated_windows(self):
        for html in (
            self.html + self.html.replace("y²", "z³"),
            self.html + self.html.replace("y²", '<img src="formula.png" alt="formula"/>'),
            self.html + self.html.replace("y²", "z" * 70),
            self.html.replace("and then", "and then z and then"),
            self.html.replace("y²", "</p><p>unrelated paragraph</p><p>y²"),
            self.html.replace("nal was", "nal became"),
            self.html.replace("</p><p>tion", "</p><h2>New section</h2><p>tion"),
        ):
            with self.subTest(html=html):
                self.assertEqual(self.score(html), self.unknown)

    def test_rejects_a_competing_source_with_the_same_prose(self):
        self.graph["nodes"].extend([
            {**self.paragraph, "id": "q"},
            *({**slot, "id": slot["id"].upper(), "anchor": "q"} for slot in self.slots),
        ])
        self.assertTrue(all(row["placement"] is None for row in self.score(self.html).values()))
