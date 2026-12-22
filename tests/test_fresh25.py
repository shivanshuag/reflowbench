from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.fresh25 import (
    METRICS, TOOLS, add_coverage, assess, audit_sample, summarize, write_blind_review,
)
from scripts.prospective20 import article_reference
from scripts.reviewed_comparison import digest, read_json
from tests.test_layer_content import make_epub


class Fresh25Test(unittest.TestCase):
    def test_bound_reference_and_outcome_counts(self):
        pages = ["Here is a complete paragraph documenting the result.\n"
                 "This formula has a clear context before x and a clear context afterwards."]
        source = b"""<article><body>
          <p>Here is a complete paragraph documenting the result.</p>
          <p>This formula has a clear context before
          <inline-formula><m:math xmlns:m="http://www.w3.org/1998/Math/MathML"><m:mi>x</m:mi></m:math>
          </inline-formula> and a clear context afterwards.</p>
        </body></article>"""
        prose, math, _ = article_reference(source, pages)
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "control.epub"
            make_epub(epub, f'<p>{prose[0]["text"]}</p><p>{math[-1]["text"]}</p>')
            scored, obligations = assess(epub, {"prose": prose, "math": math}, pages)
        self.assertEqual(obligations, {"prose": {"paragraph-1": "passed"},
                                      "inline_math": {"paragraph-2-math-1": "passed"}})
        self.assertEqual(scored["scores"]["literal"]["passed"], 1)
        self.assertEqual(scored["scores"]["flow"]["passed"], 1)

        pinned = {"prose": 1, "inline_math": 1}
        outcomes = []
        for artifact in ("returned", "refused", "error", "timeout"):
            result = {"artifact": {"status": artifact}}
            if artifact == "returned":
                result.update(scored)
            add_coverage(result, pinned)
            outcomes.append(result)
        tools = [dict(id=f"doc-{index}", tools={TOOLS[0]: record})
                 for index, record in enumerate(outcomes)]
        aggregate = summarize(tools, TOOLS[0])
        self.assertEqual(aggregate["refusal_ids"], ["doc-1"])
        self.assertEqual(aggregate["document_statuses"]["timeout"], 1)
        self.assertEqual(aggregate["coverage"]["prose"],
                         {"eligible": 4, "evaluated": 1, "judged": 1, "unavailable": 3})
        self.assertEqual(set(aggregate["scores"]), set(METRICS))

    def test_audit_sample_deduplicates_and_private_key_stays_outside_blind_input(self):
        population = [("prose", TOOLS[0], "unknown", "doc", "b"),
                      ("prose", TOOLS[0], "unknown", "doc", "a"),
                      ("prose", TOOLS[0], "unknown", "doc", "a")]
        cells = audit_sample(population)
        self.assertEqual(cells, audit_sample(reversed(population)))
        self.assertEqual(len(cells), 18)
        populated, = [cell for cell in cells if cell["population"]]
        self.assertEqual(populated["population"], 2)
        text = populated["obligation_id"]
        with TemporaryDirectory() as folder:
            root = Path(folder)
            tool = root / TOOLS[0]
            tool.mkdir()
            epub = b"original bytes"
            (tool / "doc.epub").write_bytes(epub)
            references = {"doc": {"prose": [{"id": text, "kind": "paragraph", "text": "Words."}]}}
            report = {"documents": [{"id": "doc", "tools": {TOOLS[0]: {
                "artifact": {"epub_sha256": digest(epub)},
            }}}]}
            review = root / "review"
            key = root / "key.json"
            write_blind_review(review, key, root, report, cells, references)
            (code, case), = read_json((review / "index.json").read_bytes())["cases"].items()
            self.assertEqual((review / case["epub"]).read_bytes(), epub)
            self.assertNotIn("tool", case)
            self.assertNotIn("verdict", case)
            self.assertEqual(read_json(key.read_bytes())["cases"], {code: populated})
