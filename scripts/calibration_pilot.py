"""Evaluate the pinned five-document cohort from its reviewed DocLang bundle."""

import argparse
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

from reflowbench import doclang_bundle as bundle
from reflowbench import layer_objects, linear_tables, object_calibration, raster_calibration, semantic_score
from reflowbench.element_review import encoded
from reflowbench.reading_flow import score_flow
from reflowbench.reading_text import score_text
from reflowbench.reflow_controls import score_placements
from reflowbench.semantic_reference import digest, require
from scripts.calibration_controls import MATH_AXES, joint_math_verdict, math_control, subtle_controls
from scripts.reading_pilot import counts
from scripts.placement_pilot import BASELINE_PIN, load_policy
from scripts.semantic_pilot import checked_json

CORRECTION_PIN = "eaab43b78d9250cc7ef09439ff741c627d6afbafc18c50c97f8f3e9494eb3f84"
BUNDLE_PIN = "0d267983b81c80d07e0ce35e9dd8e5f754c49d280a0b0dbd226cf60833e8cb83"
RULES_PIN = "29287fedf03159951e0c30bba8d2c3aa7e32aa11b7c3097ea58e618e37058f0b"
PLACEMENT_PIN = "aad5961aa370ebcc29d7fb0d02bdf317be9567dbb446caf1c0c4e7b9cb1b652a"


def reviewed_math(graph, review, graph_hash):
    """Apply source-pinned transcription corrections to a copy of the graph."""
    if review is None:
        return graph
    require(review["pdf_sha256"] == graph["pdf_sha256"]
            and review["effective_sha256"] == graph_hash, "Stale math correction")
    nodes = {node["id"]: node for node in graph["nodes"]}
    seen = set()
    for change in review["corrections"]:
        key = change["id"]
        node = nodes[key]
        require(key not in seen and node["kind"] == "inline-math" and "cell" not in node
                and change["page"] == node["page"] and change["reason"].strip()
                and bundle.digest(node["mathml"].encode()) == change["previous_mathml_sha256"],
                "Invalid or stale math correction")
        seen.add(key)
        math = ET.fromstring(change["mathml"])
        anchor = nodes[node["anchor"]]["text"]
        x0, y0, x1, y1 = change["bbox"]
        require(math.tag == "{http://www.w3.org/1998/Math/MathML}math"
                and "".join(math.itertext()) == anchor[node["offset"]:node["end"]] == node["text"]
                and 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1, "Correction conflicts with source span")
        nodes[key] = dict(node, bbox=change["bbox"], mathml=change["mathml"])
    return dict(graph, nodes=list(nodes.values()))


def inputs(root):
    ids, archive = bundle.verified_archive(root / "work/doclang5", BUNDLE_PIN)
    lock = bundle.load_json(archive[bundle.REVIEW_LOCK])
    reader = bundle.load_json(archive[bundle.READER_LOCK])
    breaks = bundle.load_json(archive[bundle.FLOW_BREAKS])
    docs = root / "docs"
    rules, pin = load_policy(docs / "placement-rules5.json", lock["effective_sha256"])
    require(pin == RULES_PIN, "Placement policy differs")
    reading = checked_json(docs / "reading5.json", BASELINE_PIN, "Reading baseline")
    previous = checked_json(docs / "placement5.json", PLACEMENT_PIN, "Placement baseline")
    require(set(ids) == reader["artifacts"].keys() == reading["documents"].keys()
            == previous["documents"].keys(), "Calibration cohort differs")
    corrections = checked_json(docs / "math-corrections5.json", CORRECTION_PIN, "Math corrections")
    require(corrections["version"] == 1 and corrections["documents"].keys() <= set(ids),
            "Unexpected correction cohort")
    for doc in ids:
        graph = bundle.load_json(archive[Path("recheck5/effective") / f"{doc}.json"])
        original = graph
        graph = reviewed_math(graph, corrections["documents"].get(doc), lock["effective_sha256"][doc])
        overlay = bundle.load_json(archive[Path("layers5/final") / f"{doc}.json"])
        tools = reader["artifacts"][doc]
        require(tools.keys() == reading["documents"][doc].keys()
                == previous["documents"][doc].keys(), "Calibration tool set differs")
        for tool, binding in tools.items():
            baseline = reading["documents"][doc][tool]
            old = previous["documents"][doc][tool]
            require(binding == baseline["artifact"] and binding["status"] == old["status"],
                    "Calibration artifact differs")
            yield doc, tool, graph, overlay, rules[doc], breaks.get(doc, {}).get("breaks"), baseline, old, original


def math_counts(epub, graph, objective):
    slots = score_placements(epub, graph, objective=objective)
    rows = {False: [], True: []}
    for node in graph["nodes"]:
        if node["kind"] != "inline-math":
            continue
        slot = slots.get(node["id"], {})
        rows["cell" in node].append((node["id"], {**slot, "joint": joint_math_verdict(slot)}))
    result = {}
    for name, cell in (("running_text", False), ("table_cells", True)):
        section = layer_objects.tally([slot for _, slot in rows[cell]], (*MATH_AXES, "joint"))
        if objective:
            audit = defaultdict(list)
            for identifier, slot in rows[cell]:
                combination = ", ".join(f"{axis}={layer_objects.OUTCOMES[slot.get(axis)]}" for axis in MATH_AXES)
                audit[combination].append(identifier)
            section["formula_ids_by_verdict"] = {key: sorted(identifiers) for key, identifiers in audit.items()}
        result[name] = section
    return result


def evaluate(epub, pdf, graph, overlay, rules, breaks, original=None, *, strict_evidence=False):
    require(digest(pdf) == graph["pdf_sha256"], "Unexpected source PDF bytes")
    artifact_hash = digest(epub)
    text = counts(score_text(epub, graph, overlay), "surplus_candidates", "furniture_candidates")
    semantic = semantic_score.score_epub(epub, graph, placement_rules=rules,
                                         placement_evidence=True, navigation_evidence=True,
                                         strict_evidence=strict_evidence)
    flow = score_flow(epub, graph, breaks, placement_rules=rules, placement_evidence=True,
                      strict_evidence=strict_evidence)
    placement = flow.pop("placement_order")
    require(placement == semantic["placement_order"], "Inconsistent order decisions")
    result = {
        "epub_sha256": artifact_hash, "text": text, "flow": flow,
        "placements": {"after": placement}, "main_order": semantic["main_order"],
        "rasters": raster_calibration.score(epub, graph, pdf),
        "navigation": {key: semantic[key] for key in ("headings", "toc", "notes", "external_links")},
        "linear_tables": linear_tables.score(epub, graph),
        "objects": object_calibration.score(epub, graph),
        "callouts": layer_objects.score_callouts(epub, graph, overlay["relations"]),
    }
    if any(node["kind"] == "inline-math" for node in graph["nodes"]):
        result["inline_math"] = {"before": math_counts(epub, original or graph, False),
                                 "after": math_counts(epub, graph, True)}
    require(digest(epub) == artifact_hash, "EPUB changed during calibration")
    return result


def candidate(root, identifier, epub, *, strict_evidence=False):
    for doc, _, graph, overlay, rules, breaks, _, _, original in inputs(root):
        if doc == identifier:
            pdf = root / "work/review-02/candidates/pdfs" / f"{doc}.pdf"
            report = {"version": 1, "official": False, "bundle_sha256": BUNDLE_PIN, "math_corrections_sha256": CORRECTION_PIN,
                    "placement_rules_sha256": RULES_PIN, "id": doc,
                    "candidate": evaluate(epub, pdf, graph, overlay, rules, breaks, original,
                                          strict_evidence=strict_evidence)}
            if strict_evidence:
                report["strict_evidence"] = True
            return report
    raise ValueError("Unknown document ID")


def run(root, *, strict_evidence=False):
    documents, controls, mutations = {}, {}, {}
    for doc, tool, graph, overlay, rules, breaks, baseline, old, original in inputs(root):
        if doc not in controls and any(node["kind"] == "inline-math" for node in graph["nodes"]):
            controls[doc] = math_control(graph)
            mutations[doc] = subtle_controls(graph)
        status = baseline["artifact"]["status"]
        row = documents.setdefault(doc, {})[tool] = {"status": status}
        if status != "refused":
            epub = root / "work/rerun5" / tool / f"{doc}.epub"
            pdf = root / "work/review-02/candidates/pdfs" / f"{doc}.pdf"
            require(digest(epub) == baseline["artifact"]["epub_sha256"], "Unexpected EPUB bytes")
            row.update(evaluate(epub, pdf, graph, overlay, rules, breaks, original,
                                strict_evidence=strict_evidence))
            require(row["epub_sha256"] == baseline["artifact"]["epub_sha256"], "EPUB changed")
            require(row["text"] == baseline["text"], "Selectable text baseline changed")
            for key in ("expected", "splits", "merges"):
                require(row["flow"][key] == baseline["flow"][key], f"Flow changed in {key}")
            row["placements"]["before"] = old["placement_order"]
            row["screen_fit"] = baseline["screen_fit"]
    report = {"version": 1, "official": False, "bundle_sha256": BUNDLE_PIN, "math_corrections_sha256": CORRECTION_PIN,
            "placement_rules_sha256": RULES_PIN, "placement_baseline_sha256": PLACEMENT_PIN,
            "reading_baseline_sha256": BASELINE_PIN, "math_controls": controls,
            "math_mutations": mutations, "documents": documents}
    if strict_evidence:
        report["strict_evidence"] = True
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--id")
    parser.add_argument("--epub", type=Path)
    parser.add_argument("--strict-evidence", action="store_true",
                        help="Confirm text interleaving and reject ambiguous fragment IDs")
    args = parser.parse_args()
    if (args.id is None) != (args.epub is None):
        parser.error("supply --id and --epub together")
    report = (run(args.root, strict_evidence=args.strict_evidence) if args.id is None
              else candidate(args.root, args.id, args.epub, strict_evidence=args.strict_evidence))
    args.output.write_bytes(encoded(report))
