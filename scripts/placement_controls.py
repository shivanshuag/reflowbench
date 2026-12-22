"""Exercise reviewed placements with private source text and aggregate results."""

from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from reflowbench import layer_content, reading_flow, semantic_score
from reflowbench.reflow_controls import write_epub


BODY_PAIRS = {
    "civic-qld-banana": [("p001-r003", "p001-r004")],
    "civic-wmde-cc-guide": [("p001-r0001-2", "p001-r0001-3")],
    "hal-licenses-slides-fr": [("p001-r023", "p001-r024")],
    "plos-one-0337884": [("r019", "r020")],
    "sbc-0087-ar-en": [
        ("p006-r002", "p006-r004"),
        ("p004-r004", "p006-r004"),
    ],
}

DISLOCATIONS = {
    "civic-qld-banana": ("p001-r004", "p001-r005"),
    "civic-wmde-cc-guide": ("p002-r0007-2", "p002-r0007-3"),
    "hal-licenses-slides-fr": ("p001-r006", "p001-r007"),
    "plos-one-0337884": ("sec001", "r019"),
}


def _write(path, nodes):
    blocks = []
    for node in nodes:
        tag = {"title": "h1", "heading": "h2"}.get(node["kind"], "p")
        attributes = "".join(
            f' {attribute}="{escape(node[key], quote=True)}"'
            for attribute, key in (("lang", "language"), ("dir", "direction"))
            if node.get(key)
        )
        blocks.append(f"<{tag}{attributes}>{escape(node['text'])}</{tag}>")
    write_epub(path, "".join(blocks))


def _check(condition, doc, check, members):
    if not condition:
        raise ValueError(f"{doc}: {check} control failed ({', '.join(members)})")


def _insert(order, members, slot):
    after, before = slot["after"], slot["before"]
    start = 0 if after is None else order.index(after) + 1
    stop = len(order) if before is None else order.index(before)
    if start != stop:
        raise ValueError("Control placement anchors must bound a single gap")
    return [*order[:start], *members, *order[start:]]


def count_text(path, graph, overlay, members):
    members = set(members)
    member_graph = {"nodes": [node for node in graph["nodes"] if node["id"] in members]}
    rows, exclusions, unavailable = layer_content.obligations(member_graph, overlay["policies"])
    if unavailable or exclusions or len(rows) != len(members):
        raise ValueError("Placement control requires a text obligation for every member")
    counts = layer_content.score_epub(path, rows, exclusions)["licensed"]["by_severity"]
    return tuple(sum(tier[key] for tier in counts.values()) for key in ("matched", "missing"))


def run(references, rules, *, enhanced=False):
    """Check real reviewed moves, broken moves, deletions and body reversals."""
    results = {}
    with TemporaryDirectory() as folder:
        path = Path(folder) / "control.epub"
        for doc, (graph, overlay) in references.items():
            nodes = {node["id"]: node for node in graph["nodes"]}
            source_order = overlay["categories"]["order"]["nodes"]
            doc_rules = [{key: value for key, value in rule.items() if key != "reason"}
                         for rule in rules.get(doc, ())]
            counts = dict(alternatives=0, dislocations=0, reversals=0, deletions=0,
                          body_reversals=0, body_deletions=0, stationary_reversals=0,
                          shared_slots=0)

            def write(order):
                _write(path, [nodes[key] for key in order])

            def placement(index):
                score = semantic_score.score_epub(path, graph, placement_rules=doc_rules, placement_evidence=enhanced)
                return score["placement_order"]["rules"][index]

            for index, rule in enumerate(doc_rules):
                test_stationary = index == len(doc_rules) - 1
                pair = BODY_PAIRS[doc][0]
                members = rule["members"]
                boundary = set(DISLOCATIONS[doc])
                for slot in [*rule["alternatives"], rule.get("canonical", {})]:
                    boundary.update(key for key in slot.values() if key is not None)

                # Keep the original closing anchor visible when checking a
                # dislocated group whose canonical slot is defined by edges.
                boundary.update(second for first, second in graph["order"]
                                if first in members and second not in members
                                and nodes[second]["kind"] not in layer_content.OTHER_KINDS
                                and nodes[second]["text"].strip())
                if test_stationary:
                    boundary.update(pair)
                order = [key for key in source_order if key in boundary]
                for alternative, slot in enumerate(rule["alternatives"]):
                    moved = _insert(order, members, slot)
                    write(moved)
                    row = placement(index)
                    _check(row["status"] == "alternative" and row["alternative"] == alternative,
                           doc, "valid alternative", members)
                    counts["alternatives"] += 1
                    expected = count_text(path, graph, overlay, members)
                    _check(expected[0] >= len(members) and expected[1] == 0,
                           doc, "valid alternative text", members)

                    write([key for key in moved if key != members[0]])
                    matched, missing = count_text(path, graph, overlay, members)
                    _check(matched < expected[0] and missing == expected[0] - matched
                           and placement(index)["status"] == "unresolved",
                           doc, "deleted member", members)
                    counts["deletions"] += 1

                    if test_stationary and alternative == len(rule["alternatives"]) - 1:
                        write(moved)
                        original = reading_flow.score_flow(path, graph, placement_rules=doc_rules, placement_evidence=enhanced)
                        left, right = pair
                        reversed_body = {left: right, right: left}
                        write([reversed_body.get(key, key) for key in moved])
                        damaged = reading_flow.score_flow(path, graph, placement_rules=doc_rules, placement_evidence=enhanced)
                        _check(damaged["placement_order"]["rules"][index]["status"] == "alternative"
                               and damaged["inversions"] > original["inversions"],
                               doc, "stationary body reversal beside valid move", pair)
                        counts["stationary_reversals"] += 1

                if len(members) > 1:
                    write(_insert(order, list(reversed(members)), rule["alternatives"][0]))
                    _check(placement(index)["status"] == "invalid",
                           doc, "reversed group", members)
                    counts["reversals"] += 1

                after, before = DISLOCATIONS[doc]
                write(_insert(order, members, {"after": after, "before": before}))
                _check(placement(index)["status"] == "invalid", doc, "dislocation", members)
                counts["dislocations"] += 1

            if doc == "plos-one-0337884":
                slot = {"after": "r017", "before": "sec001"}
                sharing = [(index, rule) for index, rule in enumerate(doc_rules)
                           if slot in rule["alternatives"]]
                if len(sharing) > 1:
                    combined = [key for _, rule in sharing for key in rule["members"]]
                    write(_insert(["r017", "sec001"], combined, slot))
                    rows = semantic_score.score_epub(
                        path, graph, placement_rules=doc_rules, placement_evidence=enhanced,
                    )["placement_order"]["rules"]
                    for index, rule in sharing:
                        row = rows[index]
                        _check(row["status"] == "alternative"
                               and row["alternative"] == rule["alternatives"].index(slot),
                               doc, "shared alternative", rule["members"])
                    counts["shared_slots"] += 1

            for pair in BODY_PAIRS[doc]:
                write(pair)
                original = reading_flow.score_flow(path, graph, placement_rules=doc_rules, placement_evidence=enhanced)
                original_text = count_text(path, graph, overlay, pair)
                write(reversed(pair))
                damaged = reading_flow.score_flow(path, graph, placement_rules=doc_rules, placement_evidence=enhanced)
                _check(original["inversions"] == 0 and damaged["inversions"] > 0,
                       doc, "body reversal", pair)
                counts["body_reversals"] += 1

                write(pair[:1])
                matched, missing = count_text(path, graph, overlay, pair)
                _check(original_text[0] >= len(pair) and original_text[1] == 0
                       and matched < original_text[0] and missing == original_text[0] - matched,
                       doc, "body deletion", pair)
                counts["body_deletions"] += 1
            results[doc] = counts
    return results
