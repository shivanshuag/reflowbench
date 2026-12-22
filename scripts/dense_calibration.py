"""Cross-check dense inline math on the separate archived calibration article."""

import argparse
from pathlib import Path

from reflowbench.dense_math import assess_dense_math
from reflowbench.reflow_controls import score_placements
from reflowbench.semantic_reference import digest
from scripts.calibration_pilot import BUNDLE_PIN, CORRECTION_PIN, inputs, math_counts
from scripts.dense_math import compare, merge_verdicts, public_groups, summarize, transitions
from scripts.prospective_render import TOOLS
from scripts.reviewed_comparison import require, write_new
from scripts.semantic_pilot import checked_json

CALIBRATION_PIN = "a91651a6ddf045f4dfb93e74455feb625925ec6c54daadb5cb3b0fca655daf21"
ARTICLE = "plos-one-0337884"
FORMULA_COUNT = 218


def audit(slots, groups=()):
    observation = {"expected": len(slots), "transitions": transitions(slots), "groups": groups}
    result = summarize([observation])
    result["changed_slots"] = {slot: row for slot, row in slots.items() if row["before"] != row["after"]}
    return result


def run(root):
    published = checked_json(root / "docs/calibration5.json", CALIBRATION_PIN, "Published calibration")
    require(published["official"] is False and published["strict_evidence"] is True
            and published["bundle_sha256"] == BUNDLE_PIN
            and published["math_corrections_sha256"] == CORRECTION_PIN,
            "Unexpected published calibration")
    source = published["documents"][ARTICLE]
    tools = {}
    for identifier, tool, graph, _, _, _, baseline, _, _ in inputs(root):
        if identifier != ARTICLE:
            continue
        epub = root / "work/rerun5" / tool / f"{identifier}.epub"
        epub_pin = baseline["artifact"]["epub_sha256"]
        require(digest(epub) == epub_pin == source[tool]["epub_sha256"],
                f"Calibration EPUB differs for {tool}")
        require(math_counts(epub, graph, True) == source[tool]["inline_math"]["after"],
                f"Calibration math verdicts differ for {tool}")
        anchors = {node["id"]: node["anchor"] for node in graph["nodes"] if node["kind"] == "inline-math"}
        expected = set(anchors)
        require(len(expected) == FORMULA_COUNT, f"Calibration formula inventory differs for {tool}")
        original = score_placements(epub, graph, objective=True)
        windows = score_placements(epub, graph, objective=True, exact_prose_windows=True,
                                   text_prose_windows=True)
        matches = assess_dense_math(epub, graph, {slot: row.copy() for slot, row in windows.items()})
        dense = merge_verdicts(windows, matches["slots"])
        window_slots, dense_slots = compare(original, windows, expected), compare(windows, dense, expected)
        groups = public_groups(matches["groups"], anchors, dense_slots)
        require(digest(epub) == epub_pin, f"Calibration EPUB changed for {tool}")
        tools[tool] = {
            "epub_sha256": epub_pin,
            "windows_vs_calibration": audit(window_slots),
            "dense_vs_windows": {**audit(dense_slots, groups), "group_evidence": groups},
        }
    require(tools.keys() == set(TOOLS), "Calibration tool set differs")
    return {
        "version": 1, "official": False, "document_id": ARTICLE,
        "calibration_sha256": CALIBRATION_PIN, "bundle_sha256": BUNDLE_PIN,
        "math_corrections_sha256": CORRECTION_PIN, "tools": tools,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write_new(args.out, run(args.root))


if __name__ == "__main__":
    main()
