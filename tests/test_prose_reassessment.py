"""Controls for the opt-in prose reassessment."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.passage_audit import audit_passages
from reflowbench.prose_reassessment import reassess_passage, reassess_passages
from tests.test_layer_content import make_epub


SOURCE = (
    "The regional habitat monitoring team began documenting nocturnal activity during its annual "
    "field survey and published the detailed reflections the following spring."
)
WRAPPED = SOURCE.replace("nocturnal", "noctur-\nnal")
SPLIT = SOURCE.replace("nocturnal", "noctur-</p><p>nal").replace("reflections", "reﬂections")
LINES = [
    "The archivist read the first handwritten inventory",
    "and recorded the condition of every remaining volume.",
    "The conservation team then examined the damaged bindings",
    "under indirect light before requesting additional samples.",
    "Their notes accompanied the accession records for later inspection",
    "and provided separate instructions for transporting fragile materials.",
]
INTERLEAVED = [
    "A coastal survey estimated the density of migrating animals.",
    "Laboratory equipment was delivered directly to the contractor.",
    "An unrelated spreadsheet contained quarterly electricity bills.",
    "The recording captured an unidentified radio transmission.",
    "Several runners reported unusually cold weather on Sunday.",
]


class ProseReassessmentTest(unittest.TestCase):
    def assess(self, text, html, pages=(), *, additional=()):
        nodes = [{"id": str(i), "text": item} for i, item in enumerate((text, *additional))]
        with TemporaryDirectory() as directory:
            epub = Path(directory) / "case.epub"
            make_epub(epub, html)
            baseline = audit_passages(epub, nodes, pages)
            result = reassess_passages(epub, nodes, iter(pages), baseline=baseline)
            self.assertEqual(baseline, audit_passages(epub, nodes, pages))
            self.assertEqual({key: row["literal"] for key, row in baseline.items()},
                             {key: row["literal"] for key, row in result.items()})
            if not additional:
                self.assertEqual(result["0"], reassess_passage(epub, nodes[0], iter(pages)))
            return baseline, result

    def test_pdf_wrap_and_ligature_preserve_whole_passage(self):
        pages = [WRAPPED.replace("reflections", "reﬂections")]
        baseline, result = self.assess(SOURCE, f"<p>{SPLIT}</p>", pages)
        self.assertNotEqual(baseline["0"]["audit"], "passed")
        self.assertEqual(result["0"]["audit"], "passed")
        self.assertEqual(result["0"]["evidence"], "complete-layout-match")

    def test_recovery_requires_source_wrap_and_actual_block_break(self):
        for rendered, pages in (
            (SPLIT, [SOURCE]),
            (SPLIT.replace("</p><p>", " "), [WRAPPED]),
            (SPLIT.replace("</p><p>", "<span>\n</span>"), [WRAPPED]),
            (SPLIT.replace("</p><p>", "</p><p><img src='dummy'/>"), [WRAPPED]),
            (SPLIT.replace("field survey and ", ""), [WRAPPED]),
            (SPLIT.replace("field survey and", "survey field and"), [WRAPPED]),
            (SPLIT.replace("field survey", "field survey 12"), [WRAPPED]),
        ):
            with self.subTest(rendered=rendered, pages=pages):
                _, result = self.assess(SOURCE, f"<p>{rendered}</p>", pages)
                self.assertNotEqual(result["0"]["audit"], "passed")

    def test_genuine_hyphen_and_compound_spacing(self):
        source = SOURCE.replace("nocturnal", "multi-phase")
        pages = [source, source.replace("multi-phase", "multi-\nphase")]
        _, result = self.assess(source, f"<p>{source.replace('multi-phase', 'multi-</p><p>phase')}</p>", pages[1:])
        self.assertEqual(result["0"]["audit"], "passed")
        for changed in ("multiphase", "multi</p><p>phase", "multi- phase"):
            with self.subTest(changed=changed):
                rendered = source.replace("multi-phase", changed)
                _, result = self.assess(source, f"<p>{rendered}</p>", pages[:1])
                self.assertNotEqual(result["0"]["audit"], "passed")

        start = "The multi-phase monitoring plan "
        source = SOURCE.replace("The regional habitat monitoring team ", start)
        baseline, result = self.assess(source, f"<p>{source.replace('multi-', 'multi- ')}</p>", [source])
        self.assertEqual(baseline["0"]["audit"], "unknown")
        self.assertEqual(result["0"]["evidence"], "intraword-spacing")

    def test_source_witnessed_padding_keeps_symbols_and_numbers(self):
        source = SOURCE.replace("annual field survey", "annual survey [32] with up to 9× optical magnification")
        source = source.removesuffix("spring.") + "spring (chart 4)."
        pdf = source.replace("[32]", "[ 32 ]").replace("chart 4)", "chart 4 )")
        output = pdf.replace("9×", "9 ×")
        _, result = self.assess(source, f"<p>{output}</p>", [pdf])
        self.assertEqual(result["0"]["audit"], "passed")
        for changed, pages in (
            (output, [source]),
            (output.replace("32", "23"), [pdf]),
            (output.replace("9 ×", "9 x"), [pdf]),
            (output.replace("chart 4 )", "chart 4"), [pdf]),
        ):
            with self.subTest(changed=changed):
                _, result = self.assess(source, f"<p>{changed}</p>", pages)
                self.assertNotEqual(result["0"]["audit"], "passed")

    def test_no_ambiguous_or_shared_passage_credit(self):
        markup = f"<p>{SPLIT}</p>"
        for html, additional in ((markup * 2, ()), (markup, (SOURCE,)),
                                 (markup, (SOURCE.removeprefix("The regional "),))):
            with self.subTest(additional=additional):
                _, result = self.assess(SOURCE, html, [WRAPPED], additional=additional)
                self.assertTrue(all(row["audit"] != "passed" for row in result.values()))

    def test_interleaved_damage_requires_independent_unique_anchors(self):
        source = " ".join(LINES)
        interleaved = "<p>" + " ".join(
            piece for pair in zip(LINES, INTERLEAVED + [""]) for piece in pair
        ) + "</p>"
        baseline, result = self.assess(source, interleaved, ["\n".join(LINES)])
        self.assertEqual(baseline["0"]["audit"], "failed")
        self.assertEqual(result["0"]["audit"], "failed")
        # Force structural paragraph breaks so the original single-block
        # partial rule abstains and the ordered evidence can do the work.
        split = interleaved.replace(". ", ".</p><p>")
        baseline, result = self.assess(source, split, ["\n".join(LINES)])
        self.assertEqual(baseline["0"]["audit"], "unknown")
        self.assertEqual(result["0"]["evidence"], "interleaved-text")
        for html, pages in ((split, []), (split * 2, [source]),
                            (split.replace(LINES[2], ""), [source]),
                            (split.replace(INTERLEAVED[1], '<img src="dummy"/>'), [source])):
            with self.subTest(html=html):
                _, result = self.assess(source, html, pages)
                self.assertEqual(result["0"]["audit"], "unknown")


if __name__ == "__main__":
    unittest.main()
