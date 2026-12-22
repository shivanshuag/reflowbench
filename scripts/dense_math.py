"""Replay the experimental dense inline math matcher on the frozen prospective cohort."""

import argparse
from collections import Counter
from pathlib import Path

from reflowbench.dense_math import assess_dense_math
from reflowbench.reflow_controls import score_placements
from scripts.calibration_controls import MATH_AXES, joint_math_verdict
from scripts.math_unknowns import MATH_WINDOWS_PIN
from scripts.math_windows import STATES, add_counts
from scripts.prospective20 import SELECTION_PIN, load_references, report_references
from scripts.prospective_render import TOOLS
from scripts.reviewed_comparison import require, write_new
from scripts.semantic_pilot import bind_output, checked_json

AXES = (*MATH_AXES, "joint")
FORMULA_COUNT = 78
GROUP_STATUSES = {"unique_split", "ambiguous_split", "unresolved_split"}


def with_joint(row):
    require(row.keys() == set(MATH_AXES)
            and all(value is None or type(value) is bool for value in row.values()),
            "Invalid inline math verdict")
    return {**row, "joint": joint_math_verdict(row)}


def transitions(slots):
    return {
        axis: Counter(f"{STATES[row['before'][axis]]}_to_{STATES[row['after'][axis]]}"
                      for row in slots.values())
        for axis in AXES
    }


def compare(before, after, expected):
    require(before.keys() == after.keys() == expected, "Inline math slot inventory differs")
    slots = {slot: {"before": with_joint(before[slot]), "after": with_joint(after[slot])}
             for slot in sorted(expected)}
    for slot, row in slots.items():
        for axis in AXES:
            old = row["before"][axis]
            require(old is None or row["after"][axis] is old,
                    f"Existing {axis} verdict changed for {slot}")
    return slots


def validate_baseline(original, baseline, expected, published, frozen, label):
    slots = compare(original, baseline, expected)
    require(transitions(slots) == published, f"Published math-window transitions differ for {label}")
    for axis in AXES:
        counts = Counter(STATES[row["before"][axis]] for row in slots.values())
        scores = frozen[f"inline_math_{axis}"]
        require(len(slots) == scores["expected"]
                and all(counts[state] == scores[state] for state in STATES.values()),
                f"Original frozen math scores differ for {label}/{axis}")
    return {slot: row for slot, row in slots.items() if row["before"] != row["after"]}


def merge_verdicts(baseline, additions):
    require(additions.keys() <= baseline.keys(), "Dense matcher returned an unknown slot ID")
    merged = {slot: row.copy() for slot, row in baseline.items()}
    for slot, proposed in additions.items():
        with_joint(proposed)
        for axis, value in proposed.items():
            if value is not None:
                require(baseline[slot][axis] in (None, value),
                        f"Dense matcher changed the existing {axis} verdict for {slot}")
                merged[slot][axis] = value
    return merged


def public_groups(groups, anchors, slots):
    """Copy group status and slot IDs, without exposing matcher inputs."""
    result, seen, claimed = [], set(), set()
    for group in groups:
        anchor, members, status = group["anchor_id"], group["slot_ids"], group["status"]
        resolved = group.get("resolved_slot_ids", [])
        require(len(members) == len(set(members)) >= 2
                and all(slot in anchors and anchors[slot] == anchor for slot in members)
                and len(resolved) == len(set(resolved)) and set(resolved) <= set(members)
                and status in GROUP_STATUSES,
                "Invalid dense math group")
        identity = anchor, frozenset(members)
        require(identity not in seen, "Duplicate dense math group")
        seen.add(identity)
        claimed.update(resolved)
        result.append({"anchor_id": anchor, "slot_ids": members, "status": status,
                       "resolved_slot_ids": resolved})
    require(claimed == {slot for slot, row in slots.items()
                        if row["before"]["joint"] is None and row["after"]["joint"] is not None},
            "Dense group resolutions differ from per-slot joint transitions")
    return result


def summarize(observations):
    totals = {axis: Counter() for axis in AXES}
    for observation in observations:
        add_counts(totals, observation["transitions"])
    return {
        "expected": sum(item["expected"] for item in observations),
        "transitions": totals,
        "remaining_unknown": {
            axis: sum(count for pair, count in values.items() if pair.endswith("_to_unknown"))
            for axis, values in totals.items()
        },
        "groups": Counter(group["status"] for item in observations for group in item["groups"]),
    }


def run(args):
    windows = checked_json(args.windows, MATH_WINDOWS_PIN, "Published math windows")
    results_pin = windows["results_sha256"]
    frozen = checked_json(args.frozen, results_pin, "Frozen prospective results")
    require(windows["version"] == frozen["version"] == 1
            and windows["official"] is frozen["official"] is False
            and windows["text_prose_windows"] is True and frozen["selection_sha256"] == SELECTION_PIN
            and set(windows["tools"]) == set(TOOLS), "Invalid published math-window cohort")
    rows, references = load_references(args.selection, args.root)
    reference_proof = report_references(rows, references)
    original = {row["id"]: row for row in frozen["documents"]}
    require(original.keys() == references.keys() == reference_proof.keys()
            and len(original) == len(frozen["documents"]) == 20, "Prospective cohort differs")
    documents = {}
    for identifier, row in original.items():
        reference = reference_proof[identifier]
        require(reference == row["reference"] and set(row["tools"]) == set(TOOLS),
                f"Frozen reference or tool cohort differs for {identifier}")
        graph = {"nodes": references[identifier]["math"]}
        anchors = {node["id"]: node["anchor"] for node in graph["nodes"]
                   if node["kind"] == "inline-math"}
        require(len(anchors) == reference["inline_math"], f"Inline math inventory differs for {identifier}")
        if anchors:
            documents[identifier] = {"expected": len(anchors), "reference": reference, "tools": {}}
    require(sum(row["expected"] for row in documents.values()) == FORMULA_COUNT,
            "Expected 78 frozen inline formula obligations")

    tool_totals = {}
    for tool in TOOLS:
        published = windows["tools"][tool]
        require(published["documents"].keys() == documents.keys(),
                f"Published math-window document inventory differs for {tool}")
        published_totals, changed_slots = {}, {}
        for identifier, document in documents.items():
            label = f"{tool}/{identifier}"
            graph = {"nodes": references[identifier]["math"]}
            anchors = {node["id"]: node["anchor"] for node in graph["nodes"]
                       if node["kind"] == "inline-math"}
            expected = set(anchors)
            frozen_tool = original[identifier]["tools"][tool]
            artifact = frozen_tool["artifact"]
            path, binding = bind_output(args.root / tool, identifier, artifact)
            require(path is not None, f"Missing frozen EPUB for {label}")
            old_scores = score_placements(path, graph, objective=True)
            baseline = score_placements(path, graph, objective=True, exact_prose_windows=True,
                                        text_prose_windows=True)
            baseline_transitions = published["documents"][identifier]
            changes = validate_baseline(old_scores, baseline, expected, baseline_transitions,
                                        frozen_tool["scores"], label)
            if changes:
                changed_slots[identifier] = changes
            add_counts(published_totals, baseline_transitions)
            additions = assess_dense_math(path, graph, {slot: row.copy() for slot, row in baseline.items()})
            scored = merge_verdicts(baseline, additions["slots"])
            slots = compare(baseline, scored, expected)
            groups = public_groups(additions["groups"], anchors, slots)
            bind_output(args.root / tool, identifier, artifact)
            document["tools"][tool] = {
                "epub_sha256": binding["epub_sha256"],
                "expected": len(expected),
                "slots": slots,
                "groups": groups,
                "transitions": transitions(slots),
            }
        require(changed_slots == published["changed_slots"] and published_totals == published["transitions"],
                f"Published math-window aggregate or changed slots differ for {tool}")
        tool_totals[tool] = summarize([document["tools"][tool] for document in documents.values()])

    return {
        "version": 1,
        "official": False,
        "selection_sha256": SELECTION_PIN,
        "frozen_results_sha256": results_pin,
        "math_windows_report_sha256": MATH_WINDOWS_PIN,
        "expected_per_tool": FORMULA_COUNT,
        "documents": documents,
        "tools": tool_totals,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("work/prospective20"))
    parser.add_argument("--selection", type=Path, default=Path("docs/prospective20-selection.json"))
    parser.add_argument("--frozen", type=Path, default=Path("docs/prospective20.json"))
    parser.add_argument("--windows", type=Path, default=Path("docs/math-windows20.json"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write_new(args.out, run(args))


if __name__ == "__main__":
    main()
