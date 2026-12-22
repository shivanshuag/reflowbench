"""Evaluate the pinned 20-document extension using existing reviewed references."""

import argparse
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

from reflowbench.epub import _label
from reflowbench.reading_flow import score_flow
from reflowbench.reading_text import score_text
from scripts import matrix_run as matrix
from scripts.reading_pilot import counts
from scripts.reviewed_comparison import digest, read_json, require, write_new

SELECTION_PIN = "e2fa7ffadd3788c4367f4f37e8ef8de0742daf94c5ae950d760e7d927c586570"
TOOLS = ("calibre", "vermicell", "pymupdf")
TRACKS = {
    "native_epub": ("calibre", "vermicell"),
    "extraction_shared_writer": ("pymupdf",),
    "all_tools_text": TOOLS,
}
APPROVALS = ("source_identity", "reference_transcription", "retention_and_reading_order")
SCOPES = {
    "literal_editorial_units": "Complete occurrences of reviewed retained and relocated text outside the evidence routes for tables and display math. Units follow the editorial plan.",
    "verified_plain_paragraphs": "Split, merge and order checks on unique plain JATS body paragraphs that exactly match a single reviewed retained span after whitespace and NFC normalization.",
}
OMITTED = {
    "placement_and_full_paragraph_flow": "The reference lacks reviewed block types, break permissions and placement rules.",
    "reader_tasks_and_navigation": "The reference lacks task judgments and verified navigation targets.",
    "screen_fit": "The extension did not run the browser probe.",
    "raster_text": "The reference lacks reviewed source text-to-raster anchors.",
    "objects_and_linear_tables": "The reference lacks uniform three-tool object judgments or reviewed cell structure.",
    "inline_math": "The reference lacks source-linked expression and placement reviews across the cohort.",
}


def load_selection(path):
    data = path.read_bytes()
    require(digest(data) == SELECTION_PIN, "Validation selection SHA-256 differs")
    selection = read_json(data)
    ids = [row["id"] for row in selection["documents"]]
    require(selection["version"] == 1 and len(ids) == len(set(ids)) == 20
            and not set(ids).intersection(selection["calibration_ids"])
            and set(selection["tools"]) == set(TOOLS), "Invalid validation selection")
    return selection, ids


def verified_records(path, selection, ids):
    records = {row["id"]: row for row in matrix.frozen_records(path, selection["freeze_sha256"])}
    require(set(ids) <= records.keys(), "Validation IDs differ from frozen records")
    rows = [records[identifier] for identifier in ids]
    require(all(record["disputed_item_count"] == 0
                and all(record["layer_status"].get(layer) == "verified" for layer in APPROVALS)
                for record in rows), "Expected independently verified text and order without disputes")
    return rows


def text_reference(elements, order, routed):
    """Project reviewed editorial spans onto the literal scorer's text interface."""
    nodes, policies = [], {}
    for identifier, element in elements.items():
        excluded = element["disposition"] == "exclude"
        if (identifier not in order and not excluded) or identifier in routed:
            continue
        nodes.append({"id": identifier, "kind": "text", "text": element["phrase"]})
        policies[identifier] = {
            "occurrences": int(not excluded), "representations": ["text"],
            "severity": "major", "transforms": [],
        }
    return {"nodes": nodes}, {"policies": policies}


def plain_paragraphs(parent):
    for node in parent:
        if node.tag == "sec":
            yield from plain_paragraphs(node)
        elif node.tag == "p" and not len(node):
            yield _label(node.text or "")


def paragraph_reference(jats, elements, order, routed):
    """Use only unique, plain JATS body paragraphs equal to reviewed PDF text."""
    body = ET.fromstring(jats).find("body")
    if body is None:
        return None
    phrases = Counter(plain_paragraphs(body))
    reviewed = Counter(element["phrase"] for element in elements.values())
    nodes = [
        {"id": identifier, "kind": "paragraph", "text": element["phrase"]}
        for identifier in order
        if (element := elements[identifier])["disposition"] == "retain"
        and identifier not in routed
        and phrases[element["phrase"]] == reviewed[element["phrase"]] == 1
        and element["phrase"]
    ]
    if not nodes:
        return None
    return {"nodes": nodes, "order": [
        (first["id"], second["id"]) for first, second in zip(nodes, nodes[1:])
    ]}


def add_diagnostics(args, row, reviewed):
    data, elements, order, routed = reviewed
    graph, overlay = text_reference(elements, set(order), routed)
    jats = data.get("publisher_jats")
    paragraphs = paragraph_reference(jats, elements, order, routed) if jats is not None else None
    row["diagnostic_reference"] = {
        "literal_editorial_units": sum(policy["occurrences"] for policy in overlay["policies"].values()),
        "verified_plain_paragraphs": None if paragraphs is None else len(paragraphs["nodes"]),
    }
    for tool, result in row["tools"].items():
        binding = result["artifact"]
        epub = args.runs / tool / f"{row['id']}.epub"
        if binding["status"] not in {"returned", "empty"}:
            continue
        require(digest(epub.read_bytes()) == binding["epub_sha256"], "EPUB differs before diagnostics")
        literal = score_text(epub, graph, overlay)
        result["literal_editorial_units"] = counts(
            literal, "surplus_candidates", "furniture_candidates", "unavailable_reference",
        )
        if paragraphs is not None:
            flow = score_flow(epub, paragraphs)
            result["verified_plain_paragraphs"] = counts(flow, "splits", "merges", "inversions")
        require(digest(epub.read_bytes()) == binding["epub_sha256"], "EPUB differs after diagnostics")


def diagnostic_totals(rows, tool, field):
    selected = [row for row in rows if row["diagnostic_reference"][field] is not None]
    totals = Counter()
    unscored = 0
    measured = 0
    for row in selected:
        values = row["tools"][tool].get(field)
        if values is None:
            unscored += row["diagnostic_reference"][field]
        else:
            measured += 1
            totals.update(values)
    return {
        "documents_with_reference": len(selected), "scored_documents": measured,
        "units_with_no_epub": unscored, "scored_units": dict(totals),
    }


def run(args):
    selection, ids = load_selection(args.selection)
    records = verified_records(args.manifest, selection, ids)
    ledgers = {}
    for tool in TOOLS:
        metadata, ledgers[tool] = matrix.ledger(args.runs / tool, tool, records)
        require(metadata == selection["tools"][tool], f"Ledger pin differs for {tool}")
    rows = []
    for record in records:
        reviewed = matrix.reviewed_document(args, record)
        row = matrix.measure_document(args, record, ledgers, tracks=TRACKS, reviewed=reviewed)
        add_diagnostics(args, row, reviewed)
        rows.append(row)
    return {
        "version": 1, "official": False, "cohort": selection["cohort"],
        "prior_exposure": selection["prior_exposure"], "document_count": len(rows),
        "selection_sha256": SELECTION_PIN, "freeze_sha256": selection["freeze_sha256"],
        "tools": selection["tools"], "unscored_axes": OMITTED, "diagnostic_scope": SCOPES,
        "documents": rows,
        "tracks": {name: matrix.summarize_track(name, tools, rows) for name, tools in TRACKS.items()},
        "diagnostics": {
            field: {tool: diagnostic_totals(rows, tool, field) for tool in TOOLS}
            for field in ("literal_editorial_units", "verified_plain_paragraphs")
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, default=Path("docs/validation20-selection.json"))
    parser.add_argument("--manifest", type=Path, default=Path("work/pilot50/main/frozen.json"))
    parser.add_argument("--packs", type=Path, default=Path("work/pilot50/packs"))
    parser.add_argument("--publisher", type=Path, default=Path("work/pilot50/publisher"))
    parser.add_argument("--runs", type=Path, default=Path("work/pilot50"))
    parser.add_argument("--pdfs", type=Path, default=Path("work/review-02/candidates/pdfs"))
    parser.add_argument("--specification", type=Path, default=Path("docs/ideal-epub.md"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write_new(args.out, run(args))


if __name__ == "__main__":
    main()
