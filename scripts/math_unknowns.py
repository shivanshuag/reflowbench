"""Locate unresolved inline formula slots in one pinned prospective document."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re
import unicodedata

from reflowbench.reflow_controls import _context_pairs, _phrase, _prose_pieces, score_placements
from scripts.calibration_controls import MATH_AXES, joint_math_verdict
from scripts.math_windows import STATES
from scripts.prospective20 import load_references, report_references
from scripts.reviewed_comparison import require, write_new
from scripts.semantic_pilot import bind_output, checked_json


DOCS = Path("docs")
MATH_WINDOWS_PIN = "3a22502eab60efd2e0eca841a254e1c9bf4266fcdaae383c2c71e6ecba33529c"


def whole_paragraph_eligible(anchor, equations):
    pieces = _prose_pieces(anchor["text"], equations, normalize=lambda text: re.sub(
        r"\s+", " ", unicodedata.normalize("NFC", text)))
    return bool(all(piece.strip() for piece in pieces)
                and _phrase(pieces[0], left=True) and _phrase(pieces[-1], left=False))


def build_report(root, identifier):
    windows = checked_json(DOCS / "math-windows20.json", MATH_WINDOWS_PIN, "Math windows report")
    require(windows["official"] is False and windows["text_prose_windows"] is True,
            "Expected the published text prose windows report")
    frozen = checked_json(DOCS / "prospective20.json", windows["results_sha256"], "Prospective results")
    original = next((row for row in frozen["documents"] if row["id"] == identifier), None)
    require(original is not None, f"Unknown prospective document {identifier}")
    require(original["tools"].keys() == windows["tools"].keys(), "Math windows tool cohort differs")

    rows, references = load_references(DOCS / "prospective20-selection.json", root)
    source = next(row for row in rows if row["id"] == identifier)
    reference = report_references([source], references)[identifier]
    require(reference == original["reference"], f"Reference changed for {identifier}")
    nodes = references[identifier]["math"]
    anchors = {node["id"]: node for node in nodes if node["kind"] == "paragraph"}
    grouped = defaultdict(list)
    for equation in nodes:
        if equation["kind"] == "inline-math":
            grouped[equation["anchor"]].append(equation)
    expected_slots = {equation["id"] for equations in grouped.values() for equation in equations}
    require(expected_slots, f"No inline formula obligations for {identifier}")

    epub_pins, unknown_by_tool = {}, {}
    for tool, frozen_tool in original["tools"].items():
        binding = frozen_tool["artifact"]
        path, _ = bind_output(root / tool, identifier, binding)
        transitions = windows["tools"][tool]["documents"].get(identifier)
        if path is None:
            require(transitions is None, f"Unexpected math windows results for {tool}/{identifier}")
            continue
        require(transitions is not None, f"Missing math windows results for {tool}/{identifier}")
        scores = score_placements(path, {"nodes": nodes}, objective=True, exact_prose_windows=True,
                                  text_prose_windows=True)
        require(scores.keys() == expected_slots, f"Math slot inventory differs for {tool}/{identifier}")
        joint = {slot: joint_math_verdict(axes) for slot, axes in scores.items()}
        for axis in (*MATH_AXES, "joint"):
            verdicts = joint.values() if axis == "joint" else (slot[axis] for slot in scores.values())
            counts = Counter(STATES[verdict] for verdict in verdicts)
            published = Counter()
            for transition, count in transitions[axis].items():
                published[transition.rsplit("_to_", 1)[1]] += count
            require(counts == published, f"Published {axis} verdict totals differ for {tool}/{identifier}")
        bind_output(root / tool, identifier, binding)
        epub_pins[tool] = binding["epub_sha256"]
        unknown_by_tool[tool] = {slot for slot, verdict in joint.items() if verdict is None}

    paragraphs = {}
    for anchor_id, equations in grouped.items():
        anchor = anchors[anchor_id]
        weak_context = {equation["id"] for equation, pair in
                        zip(equations, _context_pairs(anchor["text"], equations), strict=True) if not all(pair)}
        tools = {}
        for tool, unknown in unknown_by_tool.items():
            slots = [equation["id"] for equation in equations if equation["id"] in unknown]
            tools[tool] = {
                "unknown_slot_ids": slots,
                "unknown_slot_ids_without_two_sided_local_prose": [slot for slot in slots if slot in weak_context],
            }
        if any(result["unknown_slot_ids"] for result in tools.values()):
            paragraphs[anchor_id] = {
                "source_slot_count": len(equations),
                "whole_paragraph_text_window_eligible": whole_paragraph_eligible(anchor, equations),
                "tools": tools,
            }
    return {
        "version": 1,
        "document_id": identifier,
        "math_windows_report_sha256": MATH_WINDOWS_PIN,
        "frozen_results_sha256": windows["results_sha256"],
        "source_pdf_sha256": reference["pdf_sha256"],
        "source_xml_sha256": reference["source_sha256"],
        "reference_sha256": reference["reference_sha256"],
        "epub_sha256": epub_pins,
        "unknown_joint_outcomes": {tool: len(slots) for tool, slots in unknown_by_tool.items()},
        "paragraphs": paragraphs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", required=True)
    parser.add_argument("--root", type=Path, default=Path("work/prospective20"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write_new(args.out, build_report(args.root, args.id))


if __name__ == "__main__":
    main()
