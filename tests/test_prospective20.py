from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.prospective20 import article_reference, assess, order_edges, story_reference
from tests.test_layer_content import make_epub


class ProspectiveReferenceTest(unittest.TestCase):
    def test_publisher_story_uses_pdf_alignment_and_excludes_wording_conflict(self):
        html = b"""
            <a href="/bilingual.pdf">Download</a>
            <div id="text02">
              <div class="def"><h3>Texto primero.</h3></div>
              <div class="l1"><h3>First text.</h3></div>
            </div>
            <div id="text03">
              <div class="def"><h3>Texto segundo.</h3></div>
              <div class="l1"><h3>Second text.</h3></div>
            </div>
        """
        pages = ["Cover", "", "Texto primero.\nFirst text.", "Otro texto.\nSecond text.", "Credits"]
        prose, math, evidence = story_reference(
            html, pages, "https://publisher.example/story", "https://publisher.example/bilingual.pdf", "es",
        )
        self.assertEqual(math, [])
        self.assertEqual(evidence, {"pdf_body_page_offset": 1, "es_pdf_text": 1,
                                    "en_pdf_text": 2, "es_excluded_unconfirmed": 1})
        self.assertEqual(order_edges(prose), [("page-2-es", "page-3-en"), ("page-2-en", "page-3-en")])
        with self.assertRaisesRegex(ValueError, "does not link"):
            story_reference(
                html, pages, "https://publisher.example/story", "https://publisher.example/other.pdf", "es",
            )

    def test_article_requires_pdf_proof_and_records_supported_inline_offsets(self):
        xml = b"""
        <article xmlns:m="http://www.w3.org/1998/Math/MathML"><body><sec>
          <p>Here is a <italic>complete</italic> paragraph documenting the result.</p>
          <p>This source paragraph is absent from the PDF.</p>
          <p>This formula has a clear context before <inline-formula><m:math><m:mi>x</m:mi>
          </m:math></inline-formula> and a clear context afterwards.</p>
          <fig><caption><p>This caption belongs to a figure.</p></caption></fig>
        </sec></body></article>
        """
        pages = ["Here is a com-\nplete paragraph documenting the result.\n"
                 "This formula has a clear context before x and a clear context afterwards.\n"
                 "This caption belongs to a figure."]
        prose, math, evidence = article_reference(xml, pages)
        self.assertEqual([node["id"] for node in prose], ["paragraph-1"])
        self.assertEqual(evidence, {"body_paragraph_candidates": 3, "pdf_confirmed_paragraphs": 1,
                                    "pdf_context_confirmed_formulas": 1})
        equation, anchor = math
        self.assertEqual(anchor["text"][equation["offset"]:equation["end"]], "x")
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "control.epub"
            make_epub(epub, f'<p>{prose[0]["text"]}</p><p>{anchor["text"]}</p>')
            reference = {"prose": prose, "math": math}
            result = assess(epub, reference)
            self.assertEqual(result["text"]["passed"], 1)
            self.assertEqual(result["flow"]["passed"], 1)
            self.assertEqual(result["inline_math_joint"]["passed"], 1)
            with patch("scripts.prospective20.score_placements", return_value={}):
                self.assertEqual(assess(epub, reference)["inline_math_joint"]["unknown"], 1)


if __name__ == "__main__":
    unittest.main()
