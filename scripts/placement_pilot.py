"""Replay the five reviewed placement policies alongside the original order scores."""

import argparse
from pathlib import Path

from reflowbench import element_review, semantic_score
from reflowbench.reading_flow import score_flow
from reflowbench.reading_text import score_text
from reflowbench.semantic_reference import read, require
from scripts import placement_controls, reading_pilot
from scripts.doclang_parity import READER_PIN
from scripts.semantic_pilot import checked_json

BASELINE_PIN = "22444ecbd6520411baf95113440cdc5a3c92786fa17ddb50089db2aa239eb979"


def load_policy(path, hashes):
    policy, pin = read(path)
    require(policy["version"] == 1 and policy["documents"].keys() == hashes.keys(),
            "Placement review cohort differs")
    rules = {}
    for doc, row in policy["documents"].items():
        require(row["effective_sha256"] == hashes[doc], f"Stale placement review for {doc}")
        require(row["review"].strip() and isinstance(row["groups"], list)
                and all(group["reason"].strip() for group in row["groups"]),
                f"Missing placement review for {doc}")
        rules[doc] = row["groups"]
    return rules, pin


def compare(epub, graph, overlay, breaks, rules, baseline, *, enhanced=False):
    before = semantic_score.score_epub(epub, graph)
    after = semantic_score.score_epub(epub, graph, placement_rules=rules, placement_evidence=enhanced)
    for axis in ("headings", "toc", "notes"):
        require(before[axis] == after[axis], f"Placement changed {axis}")
    original = score_flow(epub, graph, breaks)
    reviewed = score_flow(epub, graph, breaks, placement_rules=rules, placement_evidence=enhanced)
    require(original == baseline["flow"], "Original flow replay differs")
    require(reviewed.pop("placement_order") == after["placement_order"],
            "Flow and semantic placement decisions differ")
    for key in ("expected", "splits", "merges"):
        require(original[key] == reviewed[key], f"Placement changed {key}")
    text = reading_pilot.counts(score_text(epub, graph, overlay),
                                "surplus_candidates", "furniture_candidates")
    require(text == baseline["text"], "Selectable text replay differs")
    member_text = []
    for rule in rules:
        matched, missing = placement_controls.count_text(epub, graph, overlay, rule["members"])
        member_text.append({"matched": matched, "missing_selectable": missing})
    require(element_review.digest(epub) == baseline["artifact"]["epub_sha256"],
            "EPUB changed during replay")
    return {
        "placement_order": after["placement_order"], "member_text": member_text,
        "original_order": before["main_order"], "reviewed_order": after["main_order"],
        "original_flow": original, "reviewed_flow": reviewed,
        "selectable_text": text,
    }


def run(root, *, enhanced=False):
    sources, artifacts, refs, _, hashes = reading_pilot.verify_inputs(root)
    baseline = checked_json(root / "docs/reading5.json", BASELINE_PIN, "Published reading pilot")
    lock = checked_json(root / "work/read5/reader.lock.json", READER_PIN, "Reader review")
    binding, breaks = reading_pilot.break_inputs(root, sources, refs, hashes)
    require(binding == lock["flow_break_review"] and artifacts == lock["artifacts"],
            "Reader evidence differs")
    rules, pin = load_policy(root / "docs/placement-rules5.json", hashes)
    controls = placement_controls.run(refs, rules, enhanced=enhanced)
    documents = {}
    for doc, tools in artifacts.items():
        rows = documents[doc] = {}
        for tool, artifact in tools.items():
            previous = baseline["documents"][doc][tool]
            require(artifact == previous["artifact"], "Baseline artifact differs")
            row = rows[tool] = {"status": artifact["status"]}
            if artifact["status"] != "refused":
                epub = root / "work/rerun5" / tool / f"{doc}.epub"
                row.update(compare(epub, *refs[doc], breaks.get(doc), rules[doc], previous, enhanced=enhanced))
    return {"version": 2 if enhanced else 1, "official": False, "placement_review_sha256": pin,
            "baseline_sha256": BASELINE_PIN, "controls": controls, "documents": documents}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--enhanced", action="store_true", help="Use reviewed placement evidence")
    args = parser.parse_args()
    result = run(args.root, enhanced=args.enhanced)
    args.output.write_bytes(element_review.encoded(result))


if __name__ == "__main__":
    main()
