import hashlib
import json
from pathlib import Path
from xml.etree.ElementTree import fromstring

import unittest

from reflowbench.content_evidence import _table, evidence_axes

PILOT = Path(__file__).resolve().parents[1] / "work" / "first5"


def _evidence(document):
    root = PILOT / document
    if not (root / "evidence.json").exists():
        raise unittest.SkipTest("Frozen pilot artifacts are local")
    raw = (root / "evidence.json").read_bytes()
    verification = json.loads((root / "verification.json").read_text())
    assert hashlib.sha256(raw).hexdigest() == verification["reviewed_sha256"]["evidence"]
    return json.loads(raw)


class ContentEvidenceTests(unittest.TestCase):
    def test_display_and_native_table_axes_for_pilot(self):
        document = "plos-one-0337884"
        evidence = _evidence(document)
        result = json.loads((PILOT / "math-result.json").read_text())
        baseline = PILOT / "calibre" / f"{document}.epub"
        candidate = PILOT / "vermicell" / f"{document}.epub"
        a = evidence_axes(evidence, baseline, result, "baseline")
        b = evidence_axes(evidence, candidate, result)
        assert a["excluded_ids"] == b["excluded_ids"]
        assert len(b["excluded_ids"]) == 63
        anchors = evidence["editorial"]["anchors"]
        assert set(b["excluded_ids"]) == {
            row["id"] for row in anchors if row["kind"] in {"table row", "display equation"}
        }
        assert b["math"]["representation"]["image"] == 18
        assert b["math"]["axes"]["meaning"] == {"pass": 20, "fail": 3}
        assert b["math"]["axes"]["visual"] == {"pass": 18, "fail": 5}
        assert b["math"]["axes"]["selectable_text"] == {"fail": 18, "unresolved": 5}
        assert a["tables"]["axes"]["native_table"] == {"fail": 5}
        assert a["tables"]["axes"]["cell_values"] == {"unresolved": 5}
        assert b["tables"]["axes"]["native_table"] == {"pass": 3, "fail": 2}
        assert b["tables"]["axes"]["structure"] == {"fail": 3, "unresolved": 2}
        assert b["visual"]["obligations"] == 7
        assert b["visual"]["axes"]["visual"] == {"unresolved": 7}
        with self.assertRaisesRegex(ValueError, "pin"):
            evidence_axes(evidence, baseline, result)


    def test_refusal_and_missing_evidence(self):
        evidence = _evidence("sbc-0087-ar-en")
        result = evidence_axes(evidence, None)
        assert result["excluded_ids"] == []
        assert result["visual"]["axes"]["visual"] == {"unresolved": 16}
        assert evidence_axes(None, None)["visual"]["obligations"] == 0


    def test_explicit_table_rows_are_routed_and_captions_remain(self):
        table = {"kind": "table-wrap", "row_span_ids": ["row"], "expected_rows": [["value"]]}
        evidence = {
            "visual_obligations": [table, {"kind": "table", "expected_rows": [["other"]]}],
            "editorial": {
                "target_order": ["caption", "row", "unclaimed"],
                "anchors": [
                    {"id": "caption", "kind": "caption"},
                    {"id": "row", "kind": "table row"},
                    {"id": "unclaimed", "kind": "table row"},
                ],
            },
        }
        result = evidence_axes(evidence, None)
        self.assertEqual(result["excluded_ids"], ["row"])
        self.assertEqual(result["tables"]["axes"]["cell_values"], {"unresolved": 2})
        for bad in (["caption"], ["absent"], ["row", "row"], "row", [True]):
            with self.subTest(bad=bad):
                table["row_span_ids"] = bad
                with self.assertRaisesRegex(ValueError, "row_span_ids"):
                    evidence_axes(evidence, None)


    def test_native_table_checks_header_scope_and_preserves_exponents(self):
        source = {"rows": [[
            {"text": "c_{1}", "role": "td", "target_role": "th", "target_scope": "row", "rowspan": 1, "colspan": 1},
            {"text": "−4×10^{−5}", "role": "td", "rowspan": 1, "colspan": 1},
        ]]}
        native = fromstring('<table><tr><th scope="row">c<sub>1</sub></th><td>-4 × 10<sup>-5</sup></td></tr></table>')
        assert _table(source, ("chapter", native), True) == {
            "native_table": True, "cell_values": True, "structure": True,
        }
        native.find(".//th").set("scope", "col")
        assert _table(source, ("chapter", native), True)["structure"] is False
        native.find(".//sup").tag = "span"
        assert _table(source, ("chapter", native), True)["cell_values"] is False
