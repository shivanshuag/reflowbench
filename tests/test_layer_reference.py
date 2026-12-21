import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from reflowbench import layer_reference as layer


class LayerReferenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.semantic = self.root / "semantic"
        self.review = self.root / "layers"
        self.paths = (self.review, self.semantic, self.root / "pdf", self.root / "packs")
        self.roles = {"author": "Author", "blind": "Reviewer"}
        self.nodes = {
            "n1": {"id": "n1", "kind": "table", "page": 1},
            "n2": {"id": "n2", "kind": "table", "page": 2},
            "n3": {"id": "n3", "kind": "exclude", "page": 2},
        }
        graph = self.write(self.semantic / "final/test.json", {"nodes": list(self.nodes.values())})
        self.base = {"documents": {"test": {
            "final_sha256": graph, "pdf_sha256": "pdf", "pages": 2,
            "deferred": {"uncertainties": 0},
        }}}
        self.write(self.semantic / "freeze.json", self.base)
        mock = patch.object(layer.semantic, "verify_frozen", side_effect=lambda *_: self.base)
        mock.start()
        self.addCleanup(mock.stop)
        self.review.mkdir()
        (self.review / "ids").write_text("test\n")
        observations = [{"page": n, "observations": ["Compared visible page"]} for n in (1, 2)]
        self.blind = {
            "version": 1, "id": "test", "pdf_sha256": "pdf", "pages": observations,
            "categories": {
                cat: {"status": "not_applicable", "basis": "Reviewed page inventory"}
                for cat in layer.CATEGORIES
            },
            "items": [{"id": "b1", "page": 1, "kind": "grid", "label": "Table",
                       "category": "tables"}],
        }
        self.blind["categories"]["tables"]["status"] = "verified"
        self.author = {k: copy.deepcopy(v) for k, v in self.blind.items() if k != "items"}
        self.author.update(graph_sha256=graph, policies={
            n: {"occurrences": int(n != "n3"), "transforms": ["identity"],
                "representations": ["excluded" if n == "n3" else "table"],
                "severity": "major", "constraints": ["Preserve order"]}
            for n in self.nodes
        }, discrepancies=[], relations=[])
        for row in self.author["categories"].values():
            row["nodes"] = []
        self.author["categories"]["tables"]["nodes"] = ["n1", "n2"]

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))
        return layer.read(path)[1]

    def seal(self):
        self.write(self.review / "author/test.json", self.author)
        self.write(self.review / "blind/test.json", self.blind)
        seal, _ = layer.collect_seal(*self.paths, self.roles)
        self.seal_hash = self.write(self.review / "seal.json", seal)

    def final(self, report=None):
        report = self.author if report is None else report
        final_hash = self.write(self.review / "final/test.json", report)
        return {
            "version": 1, "id": "test", "adjudicator": "Adjudicator",
            "seal_sha256": self.seal_hash, "final_sha256": final_hash,
            "items": {"b1": {"status": "accepted", "nodes": ["n1"], "reason": "Same grid"}},
            "categories": {cat: {"reason": "Checked reports"} for cat in layer.CATEGORIES},
            "changes": {},
        }

    def build(self, decision):
        self.write(self.review / "decisions/test.json", decision)
        return layer.build_freeze(*self.paths)

    def test_freeze_and_verify_pins(self):
        self.seal()
        manifest = self.build(self.final())
        self.write(self.review / "freeze.json", manifest)
        self.assertEqual(layer.verify_frozen(*self.paths), manifest)
        self.assertEqual(manifest["documents"]["test"]["discovery"]["tables"]["shared_nodes"], 1)
        for path in ("blind/test.json", "author/test.json", "final/test.json", "decisions/test.json"):
            with self.subTest(path=path):
                artifact = self.review / path
                original = artifact.read_bytes()
                artifact.write_bytes(original + b"\n")
                with self.assertRaises(layer.ReferenceError):
                    layer.verify_frozen(*self.paths)
                artifact.write_bytes(original)

    def test_verified_category_requires_all_typed_nodes(self):
        self.author["categories"]["tables"]["nodes"] = ["n1"]
        with self.assertRaisesRegex(layer.ReferenceError, "tables coverage"):
            self.seal()

    def test_empty_policy_collection_and_blank_rationale_fail(self):
        policies = self.author["policies"]
        self.author["policies"] = {}
        with self.assertRaisesRegex(layer.ReferenceError, "node policy coverage"):
            self.seal()
        self.author["policies"] = policies
        self.seal()
        decision = self.final()
        decision["categories"]["tables"]["reason"] = " "
        with self.assertRaisesRegex(layer.ReferenceError, "category decision"):
            self.build(decision)

    def test_missing_observation_and_exclusion_count_fail(self):
        self.author["pages"].pop()
        with self.assertRaisesRegex(layer.ReferenceError, "page coverage"):
            self.seal()
        self.author["pages"].append({"page": 2, "observations": ["Furniture"]})
        self.author["policies"]["n3"]["occurrences"] = 1
        with self.assertRaisesRegex(layer.ReferenceError, "policy occurrences"):
            self.seal()

    def test_scoped_deferral_and_inherited_deferral(self):
        self.base["documents"]["test"]["deferred"]["uncertainties"] = 3
        self.write(self.semantic / "freeze.json", self.base)
        self.seal()
        final = copy.deepcopy(self.author)
        final["categories"]["special"]["status"] = "not_reviewed"
        decision = self.final(final)
        decision["items"]["b1"] = {"status": "deferred", "reason": "Grid reading pending"}
        row = self.build(decision)["documents"]["test"]
        self.assertEqual(row["blocked_categories"], ["special", "tables"])
        self.assertEqual(row["semantic_deferred"], {"uncertainties": 3})
        self.assertFalse(row["resolved"])

    def test_changes_require_rationale_and_accepted_items_use_same_page(self):
        self.seal()
        final = copy.deepcopy(self.author)
        final["policies"]["n1"]["severity"] = "critical"
        decision = self.final(final)
        with self.assertRaisesRegex(layer.ReferenceError, "final change coverage"):
            self.build(decision)
        decision["changes"]["policies"] = {"reason": "Grid affects interpretation"}
        self.assertTrue(self.build(decision)["documents"]["test"]["resolved"])
        decision["items"]["b1"]["nodes"] = ["n2"]
        with self.assertRaisesRegex(layer.ReferenceError, "page binding"):
            self.build(decision)

    def test_discrepancy_requires_observed_evidence(self):
        self.author["discrepancies"] = [
            {"id": "d1", "page": 1, "node": "n1", "layer": "content",
             "visible": "Visual grid", "canonical": "Table", "reason": "Grid has headings"}
        ]
        with self.assertRaisesRegex(layer.ReferenceError, "discrepancy evidence"):
            self.seal()

    def test_verified_blind_category_requires_inventory(self):
        self.blind["items"] = []
        with self.assertRaisesRegex(layer.ReferenceError, "blind verified category evidence"):
            self.seal()

    def test_callout_target_label_endpoints_and_category(self):
        relation = {"id": "r1", "kind": "table-callout", "source": "n1",
                    "target": "n2", "label": "Table 2"}
        self.author["relations"] = [relation]
        with self.assertRaisesRegex(layer.ReferenceError, "callout crossrefs coverage"):
            self.seal()
        self.author["categories"]["crossrefs"] = {
            "status": "verified", "basis": "Visible callout", "nodes": ["n1", "n2"],
        }
        for field, value, error in (
            ("label", " ", "callout label"),
            ("kind", "equation-callout", "callout target kind"),
            ("source", "n3", "callout source kind"),
            ("source", "n2", "relation endpoints"),
            ("target", "missing", "relation endpoints"),
        ):
            with self.subTest(field=field, value=value):
                self.author["relations"] = [dict(relation, **{field: value})]
                with self.assertRaisesRegex(layer.ReferenceError, error):
                    self.seal()
        self.author["relations"] = [relation, {
            "id": "r2", "kind": "anchored-to", "source": "n3", "target": "n1",
        }]
        self.seal()
