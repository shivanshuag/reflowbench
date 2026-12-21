"""Replay the sealed element review and score both references against fresh EPUBs."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

from reflowbench import element_review, layer_content, layer_objects, semantic_score
from reflowbench.epub import _label, read_epub
from reflowbench.reflow_controls import run_controls, score_placements
from scripts.content_run import measure
from scripts.layer_pilot import MATRIX_PIN
from scripts.matrix_run import artifact, ledger
from scripts.semantic_pilot import METRICS, checked_json, matrix_documents

LOCK_PIN = "e5bb8fece788fd9feebd8ef0b37474da0e07f8495f3b7a7a214f2dfac6e8485f"
OBJECT_PIN = "7a26357065e8a1d46d9bf6471cd0eeca76971e458d101ff58eda982c35c755e6"
MATH_PIN = "1ed31e6c12ab05f6339359cc4c337f945683e45d6ed3fdf5fea0d1f47ee62f37"
TOOLS = layer_objects.TOOLS
require = element_review.require


def compatible_visual_rows(visual, base, effective):
    """Keep prior review evidence only when the mapped object and its captions match."""
    def manifest(graph):
        return {node["id"]: {key: value for key, value in node.items()
                            if key != "element_review"} for node in graph["nodes"]}

    previous, current = manifest(base), manifest(effective)
    accepted = {}
    for (kind, source, page), reviews in visual.items():
        nodes = [node for key, node in current.items()
                 if node["kind"] == kind and node["page"] == page
                 and source in {key, *node.get("source_ids", [])}]
        if len(nodes) != 1:
            continue
        node = nodes[0]
        keys = (node["id"], *node.get("captions", []))
        if all(current[key] == previous.get(key) for key in keys):
            accepted[kind, source, page] = reviews
    return accepted


def score_reference(epub, graph, overlay, reference_state, visual, math):
    semantic = semantic_score.score_epub(
        epub, graph, reference_state=reference_state, exploratory=True,
    )
    semantic = {key: semantic[key] for key in ("status", *METRICS) if key in semantic}
    rows, exclusions, unavailable = layer_content.obligations(graph, overlay["policies"])
    node_positions = {}
    for index, node in enumerate(graph["nodes"]):
        if node.get("text"):
            node_positions.setdefault(node["text"], index)
    reference_order = sorted(rows, key=lambda row: node_positions[row[0]])
    units = [{"id": str(index), "text": phrase}
             for index, phrase in enumerate(_label(text) for text, quota, _, _ in reference_order
                                            for _ in range(quota)) if phrase]
    text = _label(read_epub(epub)["text"])
    aligned, _ = measure(units, text, False)
    aligned = {key: aligned[key] for key in (
        "reference_units", "reference_chars", "matched_units", "matched_chars",
        "matched_edits", "unresolved_units", "matched_cer", "unit_coverage", "character_coverage",
    )}
    content = {
        **layer_content.score_epub(epub, rows, exclusions),
        "aligned": aligned,
        "unavailable": unavailable,
    }
    objects = {}
    for category in layer_objects.CATEGORIES:
        if category == "crossrefs":
            objects[category] = layer_objects.score_callouts(epub, graph, overlay["relations"])
        else:
            axes = (layer_objects.MATH_AXES if category == "math" else
                    layer_objects.DIMENSIONS[category[:-1]])
            items = layer_objects.scoped_rows(category, overlay, graph, visual, math)
            objects[category] = layer_objects.tally(items, axes)
    placements = score_placements(epub, graph)
    nodes = {node["id"]: node for node in graph["nodes"]}
    inline = defaultdict(list)
    for node in nodes.values():
        if node["kind"] == "inline-math":
            anchor_kind = nodes.get(node.get("anchor"), {}).get("kind", "unlocated")
            inline[anchor_kind].append(placements.get(node["id"], {}))
    placement_axes = ("placement", "coverage", "structure")
    aggregate = layer_objects.tally([row for rows in inline.values() for row in rows], placement_axes)
    aggregate["by_anchor_kind"] = {kind: layer_objects.tally(rows, placement_axes)
                                   for kind, rows in inline.items()}
    return {"semantic": semantic, "content": content, "objects": objects,
            "inline_math_placement": aggregate}


def effective_state(pins, review):
    deferred = pins["deferred"].copy()
    deferred["uncertainties"] = sum(
        value not in {"resolved_by_source_math_locations", "resolved_in_effective_overlay"}
        for value in review["inherited_semantic_deferrals"].values()
    )
    return {"resolved": not any(deferred.values()), "deferred": deferred}


def changed_metrics(before, after, prefix=()):
    """List score fields with different values."""
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            yield from changed_metrics(before.get(key), after.get(key), (*prefix, key))
    elif before != after:
        yield ".".join(prefix)


def common_aligned(results):
    common = [doc for doc, record in results.items()
              if all("effective" in record["tools"][tool] for tool in TOOLS)]
    counts = ("reference_units", "reference_chars", "matched_units", "matched_chars",
              "matched_edits", "unresolved_units")

    def pool(tool, reference):
        aligned = [results[doc]["tools"][tool][reference]["content"]["aligned"] for doc in common]
        return {key: sum(row[key] for row in aligned) for key in counts}

    return {
        "document_count": len(common),
        "tools": {tool: {reference: pool(tool, reference) for reference in ("base", "effective")}
                  for tool in TOOLS},
    }


def build(root, matrix_pin):
    work = root / "work"
    docs = root / "docs"
    runs = work / "rerun5"
    layers = work / "layers5"
    semantic = work / "semantic5"
    pdfs = work / "review-02/candidates/pdfs"
    reviewed = element_review.review_elements(root, lock_sha256=LOCK_PIN)["documents"]
    controls = run_controls(work / "recheck5")
    require(controls["passed"], "Corrected-reference controls failed")
    lock = element_review.load(work / "recheck5/lock.json")
    matrix, matrix_hash = matrix_documents(runs / "matrix.json")
    require(matrix_hash == matrix_pin and matrix.keys() == reviewed.keys(), "Fresh matrix pin or cohort")
    fresh_metadata = element_review.load(runs / "matrix.json")["tools"]
    require(fresh_metadata.keys() == set(TOOLS), "Fresh matrix converter cohort")
    original, original_hash = matrix_documents(docs / "matrix50.json")
    require(original_hash == MATRIX_PIN, "Historical matrix pin")
    layer_pins = element_review.load(layers / "freeze.json")["documents"]
    semantic_pins = element_review.load(semantic / "freeze.json")["documents"]
    records = [{"id": doc, "sha256": row["source_sha256"]} for doc, row in matrix.items()]
    ledgers = {}
    for tool in TOOLS:
        identity, ledgers[tool] = ledger(runs / tool, tool, records)
        require(all(fresh_metadata[tool].get(key) == val for key, val in identity.items()),
                f"Fresh ledger identity for {tool}")
    published = checked_json(docs / "five-objects.json", OBJECT_PIN, "Published visual evidence")
    math_args = SimpleNamespace(five_math=docs / "five-math.json",
                                jats=work / "source-01/xml/plos-one-0337884.xml")
    checked_json(math_args.five_math, MATH_PIN, "Published math provenance")
    results = {}
    changes = defaultdict(Counter)
    for doc, review in sorted(reviewed.items()):
        source = matrix[doc]["source_sha256"]
        pins = semantic_pins[doc]
        require(source == original[doc]["source_sha256"]
                and all(source[key] == pins[f"{key}_sha256"]
                        for key in ("pdf", "reference", "plan", "evidence")),
                f"Fresh source identity for {doc}")
        overlay = checked_json(layers / "final" / f"{doc}.json",
                               layer_pins[doc]["final_sha256"], "Layer overlay")
        base = checked_json(semantic / "final" / f"{doc}.json", pins["final_sha256"], "Base graph")
        effective_pin = lock["effective_sha256"][doc]
        effective = checked_json(work / "recheck5/effective" / f"{doc}.json",
                                 effective_pin, "Effective graph")
        record = {
            "source_sha256": source, "base_graph_sha256": pins["final_sha256"],
            "effective_graph_sha256": effective_pin,
            "scope_decisions": review["scope_decisions"],
            "inherited_blocked_categories": review["inherited_blocked_categories"],
            "inherited_semantic_deferrals": review["inherited_semantic_deferrals"],
            "layer_category_status": {key: value["status"]
                                      for key, value in overlay["categories"].items()},
            "tools": {},
        }
        require(matrix[doc]["tools"].keys() == set(TOOLS), f"Per-document tool cohort for {doc}")
        for tool in TOOLS:
            folder = runs / tool
            entry = ledgers[tool][doc]
            binding, _ = artifact(folder, doc, entry)
            require(binding == matrix[doc]["tools"][tool]["artifact"],
                    f"Fresh artifact identity for {doc}/{tool}")
            result = {"artifact": binding}
            record["tools"][tool] = result
            if binding["status"] not in {"returned", "empty"}:
                result["score_status"] = "unassessed"
                continue
            epub = folder / f"{doc}.epub"
            visual, evidence = layer_objects.visual_reviews(
                doc, tool, pdfs / f"{doc}.pdf", epub, work / "pilot25", published,
            )
            # The objective JATS identity supplies notation evidence only. Passing a
            # single edition prevents reuse of the historical math reviews.
            math, math_evidence = layer_objects.math_reviews(
                math_args, source["pdf"], {tool: epub},
            ).get(tool, ({}, None))
            corrected_visual = compatible_visual_rows(visual, base, effective)
            result["evidence"] = {
                "exact_artifact_visual_review": evidence,
                "base_visual_mappings": len(visual),
                "effective_visual_mappings": len(corrected_visual),
                "objective_jats_math": math_evidence,
            }
            result["base"] = score_reference(epub, base, overlay, pins, visual, math)
            result["effective"] = score_reference(
                epub, effective, overlay, effective_state(pins, review), corrected_visual, math,
            )
            result["score_status"] = "exploratory"
            result["changed_metrics"] = list(changed_metrics(result["base"], result["effective"]))
            changes[tool].update(result["changed_metrics"])
            require(artifact(folder, doc, entry)[0] == binding, f"Artifact changed for {doc}/{tool}")
        results[doc] = record
    return {
        "version": 1, "official": False,
        "element_lock_sha256": LOCK_PIN, "fresh_matrix_sha256": matrix_hash,
        "converter_ledgers": {tool: {key: fresh_metadata[tool][key]
                                     for key in ("version", "ledger_sha256")} for tool in TOOLS},
        "source_controls": controls, "documents": results,
        "common_aligned_content": common_aligned(results),
        "changed_metric_document_counts": {tool: dict(changes[tool]) for tool in TOOLS},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix-sha256", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = build(Path.cwd(), args.matrix_sha256)
    args.out.write_bytes(element_review.encoded(report))


if __name__ == "__main__":
    main()
