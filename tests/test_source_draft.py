from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from reflowbench.source_draft import build_draft

try:
    import pymupdf
except ImportError:
    pymupdf = None


DOI = "10.1371/journal.pone.0000001"
OTHER_DOI = "10.1371/journal.pone.0000002"
URL = "https://journals.plos.org/plosone/article"
ALIGNED = "These words should align with the text of the pinned PDF."
REVISED = "An entirely different passage belongs to another version of this work."


@unittest.skipIf(pymupdf is None, "requires reflowbench[review]")
class SourceDraftTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        self.pdf = directory / "article.pdf"
        self.xml = directory / "article.xml"
        self.source_url = f"{URL}/file?id={DOI}&type=manuscript"
        self.row = {
            "id": "plos-test",
            "url": f"{URL}/file?id={DOI}&type=printable",
            "provenance": f"{URL}?id={DOI}",
            "licence": "CC-BY-4.0",
        }
        self.write_pdf(DOI)
        self.write_xml(DOI)

    def write_pdf(self, doi):
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((50, 50), f"{ALIGNED}\nPLOS One | https://doi.org/{doi}")
            document.save(self.pdf)
        self.row["sha256"] = sha256(self.pdf.read_bytes()).hexdigest()

    def write_xml(self, doi, passage=ALIGNED):
        self.xml.write_text(f"""<article xmlns="urn:example:jats">
          <front><article-meta><article-id pub-id-type="doi">{doi}</article-id></article-meta></front>
          <body><sec id="intro"><title>Introduction</title>
            <p id="p1">{passage}<inline-formula id="m1"><tex-math>x</tex-math></inline-formula> after math.</p>
            <odd-element>Needs review.</odd-element>
            <table-wrap id="t1"><table><tr><td><inline-formula id="m2"/></td></tr></table></table-wrap>
            <fig id="f1"><label>Figure 1</label><caption><p>Example caption</p></caption></fig>
            <disp-formula id="m3"><tex-math>y</tex-math></disp-formula>
          </sec></body><back/>
        </article>""", encoding="utf-8")
        self.xml_hash = sha256(self.xml.read_bytes()).hexdigest()

    def build(self):
        return build_draft(self.row, self.pdf, self.xml, self.source_url, self.xml_hash)

    def test_draft_semantics(self):
        result = self.build()
        self.assertEqual(result["status"], "unreviewed")
        self.assertEqual(result["excluded_article_parts"], {"front": 1, "back": 1})
        self.assertEqual(result["provenance"]["jats"]["sha256"], self.xml_hash)
        self.assertEqual(result["provenance"]["pdf"]["first_page_doi"], DOI)
        section, = result["body"]["content"]
        heading, paragraph, unknown, *_ = section["content"]
        self.assertEqual(heading["section_depth"], 1)
        self.assertEqual(paragraph["source"]["id"], "p1")
        self.assertEqual(paragraph["content"][-1], " after math.")
        self.assertEqual(unknown["review"], "unsupported-element")
        inline, table, cell_math, figure, display = result["obligations"]
        self.assertNotIn("after math", inline["xml"])
        self.assertEqual(cell_math["parent_obligation"], table["source"]["path"])
        self.assertEqual(figure["caption"], "Example caption")
        self.assertEqual(display["type"], "display-math")
        self.assertEqual(result["diagnostics"]["counts"]["found_in_order"], 1)

    def test_wrong_pdf_hash(self):
        self.row["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "PDF SHA-256"):
            self.build()

    def test_wrong_xml_hash(self):
        self.xml_hash = "0" * 64
        with self.assertRaisesRegex(ValueError, "JATS SHA-256"):
            self.build()

    def test_wrong_pinned_pdf_doi(self):
        self.write_pdf(OTHER_DOI)
        with self.assertRaisesRegex(ValueError, "first-page PLOS ONE PDF DOI"):
            self.build()

    def test_wrong_pinned_xml_doi(self):
        self.write_xml(OTHER_DOI)
        with self.assertRaisesRegex(ValueError, "JATS article DOI"):
            self.build()

    def test_same_doi_revised_prose_is_flagged(self):
        self.write_xml(DOI, passage=REVISED)
        result = self.build()
        self.assertEqual(result["status"], "unreviewed")
        self.assertEqual(result["diagnostics"]["review"][0]["status"], "not_found")
