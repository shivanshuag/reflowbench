"""Measure adjacent-paragraph matching on pinned EPUBs and paired math controls."""

import argparse
from collections import Counter
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from reflowbench.reflow_controls import score_placements
from scripts.calibration_controls import MATH_AXES, joint_math_verdict, math_surface, write_epub
from scripts.prospective20 import load_references, report_references
from scripts.prospective_render import TOOLS, load_results
from scripts.reviewed_comparison import require, write_new
from scripts.semantic_pilot import bind_output, checked_json

STATES = {True: "passed", False: "failed", None: "unknown"}


def split_paragraph(fragment):
    if fragment.startswith("<p>"):
        fragment = re.sub(r" (<(?:[\w.-]+:)?math\b)", r"</p><p>\1", fragment)
        fragment = re.sub(r"(</(?:[\w.-]+:)?math>) ", r"\1</p><p>", fragment)
    return fragment


def transitions(path, graph, expected, *, text_prose_windows=False, changes=None):
    before = score_placements(path, graph, objective=True)
    after = score_placements(path, graph, objective=True, exact_prose_windows=True,
                             text_prose_windows=text_prose_windows)
    require(before.keys() == after.keys() == expected, "Math-window scoring changed the slot inventory")
    tally = {axis: Counter() for axis in (*MATH_AXES, "joint")}
    for key in expected:
        states = (
            {**row, "joint": joint_math_verdict(row)} for row in (before[key], after[key])
        )
        first, second = states
        if changes is not None and first != second:
            changes[key] = {"before": first, "after": second}
        for axis in tally:
            if first[axis] is not None:
                require(first[axis] == second[axis], "Math-window fallback changed a scored verdict")
            tally[axis][f"{STATES[first[axis]]}_to_{STATES[second[axis]]}"] += 1
    return tally


def add_counts(target, observed):
    for axis, counts in observed.items():
        target.setdefault(axis, Counter()).update(counts)


def run(args):
    artifacts = load_results(args.results, args.results_sha256)
    published = {row["id"]: row for row in checked_json(args.results, args.results_sha256,
                                                        "Prospective results")["documents"]}
    rows, references = load_references(args.selection, args.root)
    metadata = report_references(rows, references)
    controls = {}
    tools = {tool: {"documents": {}, "transitions": {}} for tool in TOOLS}
    if args.text_prose_windows:
        for result in tools.values():
            result["changed_slots"] = {}
    with TemporaryDirectory() as folder:
        control_path = Path(folder) / "control.epub"
        for identifier, entries in sorted(artifacts.items()):
            require(metadata[identifier] == published[identifier]["reference"],
                    f"Reference changed for {identifier}")
            graph = {"nodes": references[identifier]["math"]}
            expected = {row["id"] for row in graph["nodes"] if row["kind"] == "inline-math"}
            if expected:
                for damaged, name in ((False, "intact"), (True, "substituted")):
                    surface = list(math_surface(graph, damaged=damaged))
                    for split, variant in ((False, "original"), (True, "split")):
                        fragments = map(split_paragraph, surface) if split else surface
                        write_epub(control_path, "".join(fragments))
                        add_counts(controls.setdefault(f"{variant}_{name}", {}),
                                   transitions(control_path, graph, expected,
                                               text_prose_windows=args.text_prose_windows))
            for tool in TOOLS:
                artifact = entries[tool]
                path, _ = bind_output(args.root / tool, identifier, artifact)
                if path is None or not expected:
                    continue
                changed = {} if args.text_prose_windows else None
                result = transitions(path, graph, expected,
                                     text_prose_windows=args.text_prose_windows, changes=changed)
                if changed:
                    tools[tool]["changed_slots"][identifier] = changed
                bind_output(args.root / tool, identifier, artifact)
                for axis, tally in result.items():
                    previous = published[identifier]["tools"][tool]["scores"][f"inline_math_{axis}"]
                    require(all(sum(count for key, count in tally.items() if key.startswith(state + "_"))
                                == previous[state] for state in STATES.values()),
                            f"Original math scores differ for {tool}/{identifier}/{axis}")
                tools[tool]["documents"][identifier] = result
                add_counts(tools[tool]["transitions"], result)
    checked_json(args.results, args.results_sha256, "Prospective results")
    return {
        "version": 1,
        "official": False,
        "results_sha256": args.results_sha256,
        **({"text_prose_windows": True} if args.text_prose_windows else {}),
        "controls": controls,
        "tools": tools,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("work/prospective20-results.json"))
    parser.add_argument("--results-sha256", required=True)
    parser.add_argument("--selection", type=Path, default=Path("docs/prospective20-selection.json"))
    parser.add_argument("--root", type=Path, default=Path("work/prospective20"))
    parser.add_argument("--text-prose-windows", action="store_true",
                        help="Also assess textual equations in uniquely matched whole-paragraph prose windows.")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write_new(args.out, run(args))


if __name__ == "__main__":
    main()
