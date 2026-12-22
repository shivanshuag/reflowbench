"""Controls for the opt-in literal passage audit."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.passage_audit import audit_passages
from reflowbench.reading_flow import score_flow
from scripts.passage_audit import content_flow
from tests.test_layer_content import make_epub


SOURCE = ("The regional habitat monitoring team began documenting nocturnal activity during its annual "
          "field survey and published the detailed observational record the following spring.")
PDF = SOURCE.replace("nocturnal", "noctur-\nnal")


class PassageAuditTest(unittest.TestCase):
    def audit(self, html, *, pdf=PDF, texts=(SOURCE,)):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "book.epub"
            make_epub(path, html)
            return audit_passages(path, [{"id": str(i), "text": text} for i, text in enumerate(texts)], [pdf])

    def test_pdf_wrap_alternates_preserve_content(self):
        for rendering, evidence in (
            ("noctur-</p><p>nal", "pdf-attested-visible-hyphen"),
            ("noctur-nal", "pdf-attested-visible-hyphen"),
            ("noctur\u00ad</p><p>nal", "pdf-attested-wrap"),
        ):
            with self.subTest(rendering=rendering):
                row = self.audit("<p>" + SOURCE.replace("nocturnal", rendering) + "</p>")["0"]
                self.assertEqual(row["audit"], "passed")
                self.assertEqual(row["evidence"], evidence)

    def test_text_split_at_ordinary_word_space_still_passes(self):
        html = "<p>" + SOURCE.replace("field survey", "field</p><p>survey") + "</p>"
        self.assertEqual(self.audit(html)["0"]["evidence"], "literal")

    def test_no_join_or_unlicensed_hyphen(self):
        for rendering in ("noctur</p><p>nal", "noc-turnal", "noctur-</p><p>nal"):
            html = "<p>" + SOURCE.replace("nocturnal", rendering) + "</p>"
            with self.subTest(rendering=rendering):
                self.assertNotEqual(self.audit(html, pdf=SOURCE)["0"]["audit"], "passed")
        html = "<p>" + SOURCE.replace("field survey", "fieldsurvey") + "</p>"
        self.assertNotEqual(self.audit(html)["0"]["audit"], "passed")
        html = "<p>" + SOURCE.replace("nocturnal", "noc-turnal") + "</p>"
        self.assertNotEqual(self.audit(html)["0"]["audit"], "passed")

    def test_no_double_credit_for_same_or_overlapping_passage(self):
        html = "<p>" + SOURCE.replace("nocturnal", "noctur-</p><p>nal") + "</p>"
        for other in (SOURCE, SOURCE.removeprefix("The regional ")):
            with self.subTest(other=other):
                result = self.audit(html, texts=(SOURCE, other))
                self.assertEqual(sum(row["audit"] == "passed" for row in result.values()), 0)

    def test_substantive_deletion_and_ambiguity(self):
        damaged = "<p>" + SOURCE.replace("its annual ", "") + "</p>"
        self.assertEqual(self.audit(damaged)["0"]["evidence"], "bounded-text-damage")
        damaged_with_wrap = damaged.replace("nocturnal", "noctur-</p><p>nal")
        self.assertEqual(self.audit(damaged_with_wrap)["0"]["evidence"], "bounded-text-damage")
        self.assertEqual(self.audit(damaged + damaged)["0"]["audit"], "unknown")

    def test_case_change_is_a_failure(self):
        html = "<p>" + SOURCE.replace("nocturnal", "NOCTURNAL") + "</p>"
        self.assertEqual(self.audit(html)["0"]["evidence"], "case-change")

    def test_content_flow_is_paired_by_id(self):
        second = "Volunteers recorded the observations in a ledger at the end of the day."
        missing = "The author added these details in the revised printed foreword."
        texts = [SOURCE, second, missing]
        nodes = [{"id": str(i), "kind": "paragraph", "text": text} for i, text in enumerate(texts)]
        graph = {"nodes": nodes, "order": []}
        split = SOURCE.replace("field survey", "field</p><p>survey")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "book.epub"
            make_epub(path, f"<p>{split}</p><p>{second}</p>")
            passages = audit_passages(path, nodes, [PDF])
            flow = score_flow(path, graph, include_passages=True)
            by_id = flow.pop("passages")
            self.assertEqual(flow, score_flow(path, graph))
        self.assertEqual(by_id, {
            "0": {"status": "failed", "split": True},
            "1": {"status": "passed", "split": False},
            "2": {"status": "unknown", "split": False},
        })
        self.assertEqual(content_flow(passages, by_id), {
            "preserved_and_flow_passed": 1, "preserved_and_split": 1,
        })
        passages["0"]["audit"], passages["2"]["audit"] = "unknown", "passed"
        self.assertEqual(content_flow(passages, by_id), {
            "preserved_and_flow_passed": 1, "preserved_and_split": 0,
        })

    def test_object_and_hidden_alternates_cannot_satisfy_passage(self):
        for rendered in ("noctur<img src='dummy'/>nal", "noctur<span hidden=''>nal</span>"):
            html = "<p>" + SOURCE.replace("nocturnal", rendered) + "</p>"
            self.assertNotEqual(self.audit(html)["0"]["audit"], "passed")

    def test_split_witness_must_occur_in_preserved_passage(self):
        nodes = [{"id": "0", "kind": "paragraph", "text": SOURCE}]
        graph = {"nodes": nodes, "order": []}
        one_line = SOURCE.replace("nocturnal", "noctur-nal")
        stray_split = ("team began documenting nocturnal activity"
                       "</p><p>during its annual field survey and published")
        for html, splits in (
            (f"<p>{one_line}</p><p>{stray_split}</p>", 0),
            ("<p>" + SOURCE.replace("nocturnal", "noctur-</p><p>nal") + "</p>", 1),
        ):
            with self.subTest(splits=splits), TemporaryDirectory() as directory:
                path = Path(directory) / "book.epub"
                make_epub(path, html)
                observed = {}
                passages = audit_passages(path, nodes, [PDF], observed_passages=observed)
                self.assertEqual(passages["0"]["audit"], "passed")
                flow = score_flow(path, graph, include_passages=True, observed_passages=observed)
                paired = content_flow(passages, flow.pop("passages"))
                self.assertEqual(flow, score_flow(path, graph))
                self.assertEqual(flow["splits"], 1)
                self.assertEqual(paired["preserved_and_split"], splits)


if __name__ == "__main__":
    unittest.main()
