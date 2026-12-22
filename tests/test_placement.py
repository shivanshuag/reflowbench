from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.reading_flow import score_flow
from reflowbench.reflow_controls import write_epub
from reflowbench.semantic_score import score_epub


class PlacementTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "sample.epub"
        self.values = {
            "lead": "The meeting opened when everyone returned from the river.",
            "first": "Publisher details belong together in a visibly separate panel.",
            "second": "This postal address accompanies the details in the panel.",
            "abstract": "Summary",
            "middle": "The first sampling run covered the deepest channel.",
            "body": "The second sampling run covered the remaining shallow channels.",
            "end": "The samples were turned over to the laboratory afterwards.",
        }
        headings = {"abstract"}
        self.graph = {
            "id": "example",
            "nodes": [{
                "id": key, "text": value, "kind": "heading" if key in headings else "paragraph",
                **({"level": 2, "parent": None, "toc": True} if key in headings else {}),
            } for key, value in self.values.items()],
            "order": list(zip(self.values, list(self.values)[1:])),
        }
        self.rules = [{
            "members": ["first", "second"],
            "alternatives": [{"after": "middle", "before": "body"}, {"after": "end", "before": None}],
        }]

    def block(self, key):
        tag = "h2" if key == "abstract" else "p"
        return f"<{tag}>{self.values[key]}</{tag}>"

    def score(self, *keys, html=None, rules=None, enhanced=False):
        html = "".join(self.block(key) for key in keys) if html is None else html
        write_epub(self.path, html)
        rules = self.rules if rules is None else rules
        semantic = score_epub(self.path, self.graph, placement_rules=rules, placement_evidence=enhanced)
        flow = score_flow(self.path, self.graph, placement_rules=rules, placement_evidence=enhanced)
        self.assertEqual(semantic["placement_order"], flow["placement_order"])
        return semantic, flow

    def test_canonical_and_group_move(self):
        canonical, flow = self.score(*self.values)
        self.assertEqual(canonical["placement_order"]["canonical"], 1)
        self.assertEqual(flow["inversions"], 0)
        alternate, flow = self.score("lead", "abstract", "middle", "first", "second", "body", "end")
        self.assertEqual(alternate["placement_order"]["alternative"], 1)
        self.assertEqual(alternate["main_order"]["accuracy"], 1)
        self.assertEqual(flow["inversions"], 0)
        self.assertGreater(score_flow(self.path, self.graph)["inversions"], 0)
        self.assertNotIn("placement_order", score_epub(self.path, self.graph))
        self.assertEqual(self.graph["order"], list(zip(self.values, list(self.values)[1:])))

    def test_preserves_stationary_reachability_across_moved_group(self):
        _, flow = self.score("abstract", "lead", "middle", "first", "second", "body", "end")
        self.assertEqual(flow["placement_order"]["alternative"], 1)
        self.assertEqual(flow["inversions"], 0)  # Heading order does not enter prose flow.
        _, flow = self.score("abstract", "middle", "lead", "body", "end", "first", "second")
        self.assertEqual(flow["placement_order"]["alternative"], 1)
        self.assertEqual(flow["inversions"], 1)

    def test_stationary_body_reversal_after_group_is_still_an_error(self):
        _, flow = self.score("lead", "abstract", "middle", "end", "body", "first", "second",
                             rules=[{"members": ["first", "second"],
                                     "alternatives": [{"after": "body", "before": None}]}])
        self.assertEqual(flow["placement_order"]["alternative"], 1)
        self.assertEqual(flow["inversions"], 1)

    def test_deletion_duplicate_reversal_and_extra_text(self):
        side = ["lead", "abstract", "middle"]
        for members in (["second"], ["first", "first", "second"]):
            with self.subTest(members=members):
                semantic, _ = self.score(*side, *members, "body", "end")
                self.assertEqual(semantic["placement_order"]["unresolved"], 1)
                self.assertEqual(semantic["placement_order"]["unmatched_members"], 1)
        semantic, _ = self.score(*side, "second", "first", "body", "end")
        self.assertEqual(semantic["placement_order"]["invalid"], 1)
        html = "".join(self.block(key) for key in side)
        html += self.block("first") + self.block("second") + "<p>Another visible paragraph.</p>"
        html += self.block("body") + self.block("end")
        semantic, _ = self.score(html=html)
        self.assertEqual(semantic["placement_order"]["invalid"], 1)

    def test_rejects_insertion_into_a_body_paragraph(self):
        lead = "".join(self.block(key) for key in ("lead", "abstract"))
        group = self.block("first") + self.block("second")
        first, rest = self.values["middle"].split(" ", 1)
        for interruption in (
            f"<p>{first}</p>{group}<p>{rest}</p>",
            f"<p>{first}{group}{rest}</p>",
            f"<p>{first}<span>{self.values['first']} {self.values['second']}</span>{rest}</p>",
        ):
            with self.subTest(interruption=interruption):
                semantic, _ = self.score(html=lead + interruption + self.block("body") + self.block("end"))
                self.assertEqual(semantic["placement_order"]["alternative"], 0)
                self.assertEqual(semantic["placement_order"]["canonical"], 0)

    def test_shared_slot_accepts_complete_groups_in_source_order(self):
        slot = {"after": "abstract", "before": "middle"}
        rules = [{"members": [key], "alternatives": [slot]} for key in ("first", "second")]
        semantic, flow = self.score("lead", "abstract", "first", "second", "middle", "body", "end",
                                    rules=rules)
        self.assertEqual(semantic["placement_order"]["alternative"], 2)
        self.assertEqual(flow["inversions"], 0)
        semantic, _ = self.score("lead", "abstract", "second", "first", "middle", "body", "end",
                                 rules=rules)
        self.assertEqual(semantic["placement_order"]["invalid"], 2)
        semantic, _ = self.score("lead", "first", "abstract", "second", "middle", "body", "end",
                                 rules=rules)
        self.assertEqual(semantic["placement_order"]["canonical"], 1)
        self.assertEqual(semantic["placement_order"]["alternative"], 1)

    def test_empty_rules_and_invalid_rule(self):
        semantic, flow = self.score(*self.values, rules=[])
        for score in (semantic, flow):
            placement = score.pop("placement_order")
            self.assertEqual(placement["rules"], [])
        self.assertEqual(semantic, score_epub(self.path, self.graph))
        self.assertEqual(flow, score_flow(self.path, self.graph))
        with self.assertRaisesRegex(ValueError, "stationary anchors"):
            self.score(*self.values, rules=[{
                "members": ["first"], "alternatives": [{"after": "first", "before": None}],
            }])

    def test_start_anchor_and_visible_obstacles(self):
        rules = [{"members": ["first", "second"], "alternatives": [{"after": None, "before": "lead"}]}]
        order = ("first", "second", "lead", "abstract", "middle", "body", "end")
        semantic, _ = self.score(*order, rules=rules)
        self.assertEqual(semantic["placement_order"]["alternative"], 1)
        html = '<img src="drawing.png"/>' + "".join(self.block(key) for key in order)
        semantic, _ = self.score(html=html, rules=rules)
        self.assertEqual(semantic["placement_order"]["invalid"], 1)

    def test_canonical_slot_allows_unknown_furniture_without_reordering(self):
        self.rules[0]["canonical"] = {"after": "lead", "before": "abstract"}
        html = self.block("lead") + "<p>===</p>" + self.block("first") + self.block("second")
        html += "<p>1</p>" + "".join(self.block(key) for key in ("abstract", "middle", "body", "end"))
        semantic, _ = self.score(html=html)
        self.assertEqual(semantic["placement_order"]["canonical"], 1)
        semantic, _ = self.score("lead", "middle", "first", "second", "abstract", "body", "end")
        self.assertEqual(semantic["placement_order"]["invalid"], 1)

    def test_visible_anchor_can_rule_out_an_alternative_with_missing_anchor(self):
        self.rules[0]["alternatives"] = [{"after": "abstract", "before": "body"}]
        semantic, _ = self.score("lead", "middle", "body", "first", "second", "end")
        self.assertEqual(semantic["placement_order"]["invalid"], 1)

    def test_enhanced_move_with_split_and_merged_stationary_witnesses(self):
        midpoint = "The first sampling run"
        tail = self.values["middle"].removeprefix(midpoint).strip()
        html = self.block("lead") + f"<p>Summary {midpoint}</p><p>{tail}</p>"
        html += f"<p>{self.values['first']} {self.values['second']}</p>"
        html += f"<p>{self.values['body']} {self.values['end']}</p>"
        semantic, _ = self.score(html=html)
        self.assertEqual(semantic["placement_order"]["unresolved"], 1)
        semantic, flow = self.score(html=html, enhanced=True)
        self.assertEqual(semantic["placement_order"]["alternative"], 1)
        self.assertEqual(flow["inversions"], 0)

    def test_enhanced_canonical_with_list_marker_and_contextual_quotation(self):
        self.rules[0]["canonical"] = {"after": "lead", "before": "abstract"}
        self.graph["nodes"][0]["text"] = self.values["lead"].replace("meeting", "\u200bmeeting")
        html = f"<p>● {self.values['lead']}</p>" + self.block("first") + self.block("second")
        html += "".join(self.block(key) for key in ("abstract", "middle", "body", "end"))
        html += f"<p>The minutes quote their opening: {self.values['lead']} A note follows.</p>"
        semantic, _ = self.score(html=html, enhanced=True)
        self.assertEqual(semantic["placement_order"]["canonical"], 1)

    def test_enhanced_anchors_require_complete_text_and_verified_context(self):
        middle = self.values["middle"]
        prefix = self.block("lead") + self.block("abstract")
        suffix = "".join(self.block(key) for key in ("first", "second", "body", "end"))
        for witness, reason in (
            ("", "no_exact_text"),
            (f"<p>{middle.removesuffix('channel.')}</p>", "partial_text"),
            (f"<p>{middle.replace('deepest', 'shallowest')}</p>", "partial_text"),
            (f"<p>Unverified prefix. {middle}</p>", "embedded_text"),
            (self.block("middle") + f"<p>{middle} Other text follows.</p>", "duplicate_text"),
        ):
            with self.subTest(witness=witness):
                semantic, _ = self.score(html=prefix + witness + suffix, enhanced=True)
                [row] = semantic["placement_order"]["rules"]
                self.assertEqual(row["status"], "unresolved")
                self.assertEqual(row["anchor_evidence"]["middle"], reason)

    def test_enhanced_move_rejects_incomplete_interrupted_and_embedded_members(self):
        prefix = "".join(self.block(key) for key in ("lead", "abstract", "middle"))
        suffix = self.block("body") + self.block("end")
        first, second = self.values["first"], self.values["second"]
        for group, evidence in (
            (f"<p>{second}</p>", {"first": "no_exact_text"}),
            (f"<p>{first} {first} {second}</p>", {"first": "duplicate_text"}),
            (f"<p>{first.removesuffix('panel.')}</p><p>{second}</p>", {"first": "partial_text"}),
            (f"<p>Publisher details belong together</p><p>Unrelated prose.</p>"
             f"<p>in a visibly separate panel.</p><p>{second}</p>", {"first": "interrupted_text"}),
            (f"<p>{first} <span hidden='hidden'>{second}</span></p>", {"second": "no_exact_text"}),
            (f"<p>Unverified prefix. {first} {second}</p>", None),
        ):
            with self.subTest(group=group):
                semantic, _ = self.score(html=prefix + group + suffix, enhanced=True)
                [row] = semantic["placement_order"]["rules"]
                self.assertEqual(row["status"], "unresolved")
                if evidence is None:
                    self.assertEqual(row["reason"], "member_boundary_inside_block")
                else:
                    self.assertEqual(row["member_evidence"], evidence)
