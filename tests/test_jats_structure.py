import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("jats_structure", ROOT / "scripts" / "jats_structure.py")
script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(script)
structure = script.structure


class JatsStructureTests(unittest.TestCase):
    def test_spans_and_nested_table(self):
        result = structure(b"""<article><body><table-wrap id="top"><table>
          <thead><tr><th id="header" rowspan="2" colspan="3">A <italic>header</italic></th></tr></thead>
          <tbody><tr><td headers="header">Outer<table><tr><td>Inner</td></tr></table> tail</td></tr></tbody>
        </table></table-wrap></body></article>""")
        _, outer, inner = result["tables"]
        self.assertEqual(len(outer["rows"]), 2)
        header = outer["rows"][0]["cells"][0]
        self.assertEqual((header["text"], header["rowspan"], header["colspan"]), ("A header", "2", "3"))
        cell = outer["rows"][1]["cells"][0]
        self.assertEqual((cell["text"], cell["headers"]), ("Outer tail", ["header"]))
        self.assertEqual(inner["parent_table"], outer["node"])
        self.assertEqual(inner["rows"][0]["cells"][0]["text"], "Inner")

    def test_multi_target_lost_duplicate_and_outside(self):
        result = structure(b"""<article><body><sec id="s"><title>Top</title><sec id="s2">
          <xref ref-type="table" rid="T1 T2 T3">tables</xref><xref rid="R1">ref</xref>
          <table-wrap id="T1"/><table-wrap id="T3"/><table-wrap id="T3"/>
        </sec></sec></body><back><ref id="R1"/></back></article>""")
        tables, reference = result["xrefs"]
        self.assertEqual([ref["status"] for ref in tables["references"]],
                         ["body", "unresolved", "ambiguous"])
        self.assertEqual(reference["references"][0]["status"], "outside_body")
        parent, child = result["sections"]
        self.assertEqual(child["parent_section"], parent["node"])
        self.assertEqual(tables["section"], child["node"])
