"""Positive and adversarial controls for supplementary prose compatibility."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.passage_audit import audit_passages
from reflowbench.prose_compatibility import compatibility_candidates
from reflowbench.prose_reassessment import reassess_passages
from tests.test_layer_content import make_epub


SOURCE = ("The laboratory team carefully described the population average µ during its "
          "fieldwork and recorded their conclusions for later inspection.")


class ProseCompatibilityTest(unittest.TestCase):
    def assess(self, text, markup, *, pages=(), other=(), artificial=None):
        nodes = [{"id": str(index), "text": value} for index, value in enumerate((text, *other))]
        with TemporaryDirectory() as directory:
            epub = Path(directory) / "case.epub"
            make_epub(epub, markup)
            original = audit_passages(epub, nodes, pages)
            revised = reassess_passages(epub, nodes, pages, baseline=original)
            if artificial:
                revised["0"].update(artificial)
            saved = deepcopy((original, revised))
            extra = compatibility_candidates(epub, nodes, iter(pages),
                                             original=original, revised=revised)
            self.assertEqual((original, revised), saved)
        return original, revised, extra

    def test_standalone_alias_in_both_directions(self):
        for source_glyph, output_glyph in (("µ", "μ"), ("μ", "µ")):
            text = SOURCE.replace("µ", source_glyph)
            markup = f"<p>{SOURCE.replace('µ', f'<em>{output_glyph}</em>')}</p>"
            with self.subTest(direction=source_glyph):
                original, revised, extra = self.assess(text, markup, pages=[text])
                self.assertEqual(original["0"]["evidence"], "bounded-text-damage")
                self.assertEqual(extra["0"], {
                    "evidence": "standalone-micro-sign-greek-mu",
                    "original": original["0"]["audit"], "revised": revised["0"]["audit"],
                })

    def test_ordinary_prose_punctuation(self):
        for reference in ("« µ »", "(µ)", "µ,"):
            text = SOURCE.replace("µ", reference)
            with self.subTest(reference=reference):
                _, _, extra = self.assess(text, f"<p>{text.replace('µ', 'μ')}</p>")
                self.assertEqual(set(extra), {"0"})

    def test_pdf_licensed_wrap_and_ligature(self):
        text = SOURCE.replace("fieldwork", "annual field survey").replace("conclusions", "reflections")
        output = (text.replace("µ", "μ").replace("population", "popu-</p><p>lation")
                  .replace("reflections", "reﬂections"))
        pages = [text.replace("population", "popu-\nlation")]
        _, _, extra = self.assess(text, f"<p>{output}</p>", pages=pages)
        self.assertEqual(set(extra), {"0"})
        _, _, extra = self.assess(text, f"<p>{output}</p>", pages=[text])
        self.assertEqual(extra, {})

    def test_duplicate_and_competing_passages(self):
        changed = f"<p>{SOURCE.replace('µ', 'μ')}</p>"
        literal = f"<p>{SOURCE}</p>"
        for markup, other in (
            (changed + changed, ()),
            (changed + literal, ()),
            (changed, (SOURCE,)),
            (changed, (SOURCE.replace("µ", "μ"),)),
            (changed, (SOURCE.removeprefix("The laboratory "),)),
            (changed, (SOURCE.replace("µ", "μ").removeprefix("The laboratory "),)),
        ):
            with self.subTest(markup=markup, other=other):
                _, _, extra = self.assess(SOURCE, markup, other=other)
                self.assertEqual(extra, {})

    def test_no_units_identifiers_equations_symbols_or_compatibility_folds(self):
        for term in (
            "µm", "µ-1", "µ_1", "µ₁", "sampleµ", "2µ", "2 µ", "µ m", "µ = 4",
            "± µ", "x/µ", "x µ", "(µ, σ)", "(x, µ)", "f(µ)", "f( µ )", "`µ`", "µ μ",
            "with identifier µ", "with Unicode code point µ", "with character µ",
        ):
            text = SOURCE.replace("µ", term)
            with self.subTest(term=term):
                _, _, extra = self.assess(text, f"<p>{text.replace('µ', 'μ')}</p>")
                self.assertEqual(extra, {})
        for replacement in ("∓", "𝜇", "Μ", "u"):
            with self.subTest(replacement=replacement):
                _, _, extra = self.assess(SOURCE, f"<p>{SOURCE.replace('µ', replacement)}</p>")
                self.assertEqual(extra, {})

    def test_no_explicit_character_instruction(self):
        for text in (
            "Please enter the character µ in the box that appears after you select the second option.",
            "Please type µ into the box after selecting the second option.",
            "The laboratory team labels its inventory field as µ when referencing the initial trial.",
        ):
            with self.subTest(text=text):
                _, _, extra = self.assess(text, f"<p>{text.replace('µ', 'μ')}</p>")
                self.assertEqual(extra, {})

    def test_no_protected_or_interleaved_markup(self):
        for rendered in (
            "<math><mi>μ</mi></math>", "<span role='math'>μ</span>",
            "<span class='math-inline'>μ</span>", "<var>μ</var>", "<sub>μ</sub>",
            "<span style='vertical-align: super'>μ</span>", "<sup>μ</sup>",
            "<code>μ</code>", "<kbd>μ</kbd>", "<samp>μ</samp>",
            "<span style='display: none'>μ</span>", "<span style='visibility:hidden'>μ</span>",
            "<span style='color:red; DISPLAY:/* skip */none !important'>μ</span>",
            "<span style='user-select: none'>μ</span>", "<span style='opacity: 0'>μ</span>",
            "<span inert='inert'>μ</span>", "<span hidden='hidden'>invisible text</span>μ",
            "<img src='pixel.png'/>μ",
            "μ and a separate substantial interruption",
        ):
            with self.subTest(rendered=rendered):
                _, _, extra = self.assess(SOURCE, f"<p>{SOURCE.replace('µ', rendered)}</p>")
                self.assertEqual(extra, {})

    def test_no_additional_damage_or_existing_credit(self):
        for changed in (
            SOURCE.replace("µ", "μ").replace("population ", ""),
            SOURCE.replace("µ", "μ").replace("recorded", "reported"),
            SOURCE.replace("µ", "μ").replace("fieldwork", "ﬁeldw ork"),
            SOURCE.replace("µ", "μ").replace("conclusions", "conclusioｎs"),
            SOURCE,
        ):
            with self.subTest(changed=changed):
                _, _, extra = self.assess(SOURCE, f"<p>{changed}</p>")
                self.assertEqual(extra, {})
        for damage in ("interleaved-text", "intraword-spacing", "case-change"):
            with self.subTest(damage=damage):
                _, _, extra = self.assess(SOURCE, f"<p>{SOURCE.replace('µ', 'μ')}</p>",
                                         artificial={"audit": "failed", "evidence": damage})
                self.assertEqual(extra, {})


if __name__ == "__main__":
    unittest.main()
