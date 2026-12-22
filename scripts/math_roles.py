"""Replay reviewed source notation roles against the pinned EPUBs."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from reflowbench.inline_math import BARRIER, _epub_bodies
from reflowbench.placement_math import compare_slot, matches_experimental_notation
from reflowbench.reflow_controls import (
    _context_pairs, _locate_prose_slot, _prose_runs, _prose_window, compact, interval, score_placements,
)
from scripts.prospective20 import load_references, report_references
from scripts.prospective_render import TOOLS, load_results
from scripts.reviewed_comparison import digest, read_json, require, write_new
from scripts.semantic_pilot import bind_output, checked_json


def bind_roles(roles, reference, metadata):
    require(roles["version"] == 1, "Unsupported role manifest version")
    for field in ("source_sha256", "reference_sha256"):
        require(roles[field] == metadata[field], f"Role manifest differs from {field}")
    formulas = {row["id"]: row for row in reference["math"] if row["kind"] == "inline-math"}
    bound = {}
    for key, row in roles["slots"].items():
        name = row.keys() - {"mathml_sha256"}
        require(key in formulas and name in ({"named_numerator"}, {"conditional_bar_at"}),
                f"Invalid reviewed role for {key}")
        formula = formulas[key]
        require(digest(formula["mathml"].encode()) == row["mathml_sha256"],
                f"Role manifest MathML differs for {key}")
        bound[key] = {field: row[field] for field in name}
    return bound


def replay(epub, graph, annotations):
    nodes = {row["id"]: row for row in graph["nodes"]}
    by_anchor = defaultdict(list)
    for row in nodes.values():
        if row["kind"] == "inline-math" and nodes[row["anchor"]]["kind"] == "paragraph" and "cell" not in row:
            by_anchor[row["anchor"]].append(row)
    contexts = {}
    for key, equations in by_anchor.items():
        ordered = sorted(equations, key=interval)
        for equation, pair in zip(ordered, _context_pairs(nodes[key]["text"], ordered), strict=True):
            if all(pair):
                contexts[equation["id"]] = pair
    counts = Counter(contexts.values())
    windows = [_prose_window(run) for _, body in _epub_bodies(epub)
               for run in _prose_runs(body, strict=True)]
    located = {}
    for key, pair in contexts.items():
        if counts[pair] == 1:
            slot = _locate_prose_slot(windows, *pair, len(compact(nodes[key]["text"])))
            if slot is not None:
                located[key] = slot
    original = score_placements(epub, graph, objective=True)
    scores = {}
    for key, annotation in annotations.items():
        row = {"original": original[key], "status": "unlocated"}
        scores[key] = row
        if key not in located:
            continue
        index, start, end, gap = located[key]
        if any(other != key and other_index == index
               and (max(start, other_start) < min(end, other_end) or (start, end) == (other_start, other_end))
               for other, (other_index, other_start, other_end, _) in located.items()):
            continue
        raw = windows[index][1][start:end]
        row["observed"] = "".join(char for char, _ in raw).strip()
        row["standard_at_location"] = {"placement": bool(gap), **compare_slot(gap, nodes[key])}
        if any(char == BARRIER for char, _ in raw):
            row["status"] = "opaque"
        elif row["standard_at_location"]["structure"] is True:
            row["status"] = "standard_match"
        elif matches_experimental_notation(raw, nodes[key], **annotation):
            row["status"] = "recognized"
        else:
            row["status"] = "different"
    return scores


def run(args):
    role_data = args.roles.read_bytes()
    roles = read_json(role_data)
    identifier = roles["document"]
    published = checked_json(args.results, args.results_sha256, "Prospective results")
    artifacts = load_results(args.results, args.results_sha256)
    rows, references = load_references(args.selection, args.root)
    metadata = report_references(rows, references)[identifier]
    require(metadata == next(row["reference"] for row in published["documents"] if row["id"] == identifier),
            f"Reference changed for {identifier}")
    annotations = bind_roles(roles, references[identifier], metadata)
    graph = {"nodes": references[identifier]["math"]}
    results = {}
    for tool in TOOLS:
        artifacts_for_tool = artifacts[identifier][tool]
        path, binding = bind_output(args.root / tool, identifier, artifacts_for_tool)
        require(path is not None, f"Missing reviewed EPUB for {tool}/{identifier}")
        results[tool] = {"epub_sha256": binding["epub_sha256"], "slots": replay(path, graph, annotations)}
        bind_output(args.root / tool, identifier, artifacts_for_tool)
    require(args.roles.read_bytes() == role_data, "Role manifest changed during replay")
    checked_json(args.results, args.results_sha256, "Prospective results")
    return {
        "version": 1, "official": False, "document": identifier, "results_sha256": args.results_sha256,
        "roles_sha256": digest(role_data), "reference": metadata, "tools": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("docs/prospective20.json"))
    parser.add_argument("--results-sha256", required=True)
    parser.add_argument("--selection", type=Path, default=Path("docs/prospective20-selection.json"))
    parser.add_argument("--root", type=Path, default=Path("work/prospective20"))
    parser.add_argument("--roles", type=Path, default=Path("docs/inline-math-roles.json"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write_new(args.out, run(args))


if __name__ == "__main__":
    main()
