"""Replay inline math displacement evidence on frozen prospective EPUBs."""

import argparse
from collections import Counter
from pathlib import Path

from reflowbench.math_displacement import assess_math_displacement, assess_script_relocation
from scripts.dense_math import FORMULA_COUNT
from scripts.math_unknowns import MATH_WINDOWS_PIN
from scripts.prospective20 import SELECTION_PIN, load_references, report_references
from scripts.prospective_render import TOOLS
from scripts.reviewed_comparison import require, write_new
from scripts.semantic_pilot import bind_output, checked_json


def run(args, *, script_relocation=False):
    windows = checked_json(args.windows, MATH_WINDOWS_PIN, "Published math windows")
    pin = windows["results_sha256"]
    frozen = checked_json(args.frozen, pin, "Frozen prospective results")
    require(frozen["official"] is False and frozen["selection_sha256"] == SELECTION_PIN,
            "Invalid frozen prospective results")
    rows, references = load_references(args.selection, args.root)
    proof = report_references(rows, references)
    original = {row["id"]: row for row in frozen["documents"]}
    require(original.keys() == proof.keys() and len(original) == len(frozen["documents"]) == 20,
            "Prospective document inventory differs")
    totals = {tool: Counter() for tool in TOOLS}
    relocation_totals = {tool: Counter() for tool in TOOLS}
    documents, formula_count = {}, 0
    for identifier, reference in references.items():
        source = original[identifier]
        require(source["reference"] == proof[identifier] and set(source["tools"]) == set(TOOLS),
                f"Frozen reference or tool inventory differs for {identifier}")
        expected = proof[identifier]["inline_math"]
        formula_count += expected
        if not expected:
            continue
        document = documents[identifier] = {"inline_math": expected, "tools": {}}
        graph = {"nodes": reference["math"]}
        for tool in TOOLS:
            artifact = source["tools"][tool]["artifact"]
            path, binding = bind_output(args.root / tool, identifier, artifact)
            require(path is not None, f"Missing frozen EPUB for {tool}/{identifier}")
            evidence = assess_math_displacement(path, graph)
            relocation = assess_script_relocation(path, graph) if script_relocation else []
            bind_output(args.root / tool, identifier, artifact)
            counts = Counter(row["status"] for row in evidence)
            totals[tool].update(counts)
            document["tools"][tool] = {"epub_sha256": binding["epub_sha256"],
                                       "groups": evidence, "counts": counts}
            if script_relocation:
                document["tools"][tool]["script_relocation"] = relocation
                relocation_totals[tool].update(row["status"] for row in relocation)
    require(formula_count == FORMULA_COUNT, "Frozen inline math inventory differs")
    result = {"version": 1, "official": False, "selection_sha256": SELECTION_PIN,
              "frozen_results_sha256": pin, "math_windows_report_sha256": MATH_WINDOWS_PIN,
              "expected_per_tool": formula_count, "documents": documents, "tools": totals}
    if script_relocation:
        result["script_relocation"] = relocation_totals
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("work/prospective20"))
    parser.add_argument("--selection", type=Path, default=Path("docs/prospective20-selection.json"))
    parser.add_argument("--frozen", type=Path, default=Path("docs/prospective20.json"))
    parser.add_argument("--windows", type=Path, default=Path("docs/math-windows20.json"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--script-relocation", action="store_true")
    args = parser.parse_args()
    write_new(args.out, run(args, script_relocation=args.script_relocation))


if __name__ == "__main__":
    main()
