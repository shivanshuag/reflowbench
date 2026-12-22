"""Replay the separate passage audit on the 51 frozen prospective EPUBs."""

import argparse
from collections import Counter
from pathlib import Path

import pymupdf

from reflowbench.passage_audit import audit_passages
from reflowbench.reading_flow import score_flow
from scripts.prospective20 import SELECTION_PIN, TOOLS, load_references, order_edges, report_references
from scripts.reviewed_comparison import digest, read_json, require, write_new


def content_flow(passages, flow):
    """Pair evidence by source ID before aggregating co-occurrence."""
    require(passages.keys() == flow.keys(), "Passage and flow IDs differ")
    preserved = [identifier for identifier, item in passages.items() if item["audit"] == "passed"]
    return {
        "preserved_and_flow_passed": sum(flow[key]["status"] == "passed" for key in preserved),
        "preserved_and_split": sum(flow[key]["split"] for key in preserved),
    }


def totals(documents):
    result = {}
    for tool in TOOLS:
        records = [row["tools"][tool] for row in documents]
        passages = [item for row in records for item in row.get("passages", {}).values()]
        paired = Counter()
        for row in records:
            paired.update(row.get("content_flow", {}))
        result[tool] = {
            "content_flow": dict(paired),
            "epubs": sum("passages" in row for row in records),
            "expected": len(passages),
            "skipped_passages": sum(row.get("unavailable_passages", 0) for row in records),
            "literal": {key: sum(item["literal"] == key for item in passages)
                        for key in ("passed", "failed", "unknown")},
            "audit": {key: sum(item["audit"] == key for item in passages)
                      for key in ("passed", "failed", "unknown")},
            "transitions": dict(Counter(f'{item["literal"]}_to_{item["audit"]}' for item in passages)),
            "evidence": dict(Counter(item["evidence"] for item in passages if "evidence" in item)),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("work/prospective20"))
    parser.add_argument("--selection", type=Path, default=Path("docs/prospective20-selection.json"))
    parser.add_argument("--reference-lock", type=Path, default=Path("docs/prospective20-lock.json"))
    parser.add_argument("--frozen", type=Path, default=Path("docs/prospective20.json"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    lock, frozen = args.reference_lock.read_bytes(), args.frozen.read_bytes()
    baseline = read_json(frozen)
    require(baseline["reference_lock_sha256"] == digest(lock),
            "Frozen result does not bind the supplied reference lock")
    rows, references = load_references(args.selection, args.root)
    proof = report_references(rows, references)
    require(read_json(lock) == {"version": 1, "selection_sha256": SELECTION_PIN, "documents": proof},
            "Source obligations differ from the frozen reference lock")
    baseline_rows = {row["id"]: row for row in baseline["documents"]}
    documents = []
    for row in rows:
        identifier = row["id"]
        nodes = references[identifier]["prose"]
        pdf = (args.root / "pdfs" / f"{identifier}.pdf").read_bytes()
        require(digest(pdf) == row["pdf_sha256"], f"PDF changed for {identifier}")
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            pages = [page.get_text() for page in document]
        tools = {}
        for tool in TOOLS:
            original = baseline_rows[identifier]["tools"][tool]
            artifact = original["artifact"]
            status = artifact["status"]
            if "scores" not in original:
                tools[tool] = {"status": status, "unavailable_passages": len(nodes)}
                continue
            epub = args.root / tool / f"{identifier}.epub"
            require(digest(epub.read_bytes()) == artifact["epub_sha256"], f"EPUB changed for {identifier}/{tool}")
            observed = {}
            passages = audit_passages(epub, nodes, pages, observed_passages=observed)
            require(digest(epub.read_bytes()) == artifact["epub_sha256"], f"EPUB changed for {identifier}/{tool}")
            literal = Counter(item["literal"] for item in passages.values())
            require(len(passages) == original["scores"]["text"]["expected"]
                    and all(literal[key] == original["scores"]["text"][key]
                            for key in ("passed", "failed", "unknown")),
                    f"Literal replay differs from frozen counts for {identifier}/{tool}")
            flow = score_flow(epub, {"nodes": nodes, "order": order_edges(nodes)},
                              include_passages=True, observed_passages=observed)
            require(digest(epub.read_bytes()) == artifact["epub_sha256"], f"EPUB changed for {identifier}/{tool}")
            flow_passages = flow.pop("passages")
            require(flow == original["scores"]["flow"],
                    f"Flow replay differs from frozen counts for {identifier}/{tool}")
            tools[tool] = {"status": status, "epub_sha256": artifact["epub_sha256"], "passages": passages,
                           "content_flow": content_flow(passages, flow_passages)}
        documents.append({"id": identifier, "reference_sha256": proof[identifier]["reference_sha256"],
                          "pdf_sha256": row["pdf_sha256"], "tools": tools})
    common = [row for row in documents if all("passages" in row["tools"][tool] for tool in TOOLS)]
    require([row["id"] for row in common] == baseline["common_scored"]["ids"],
            "Common EPUB set differs from frozen results")
    write_new(args.out, {
        "version": 1, "official": False, "selection_sha256": SELECTION_PIN,
        "reference_lock_sha256": digest(lock), "frozen_scores_sha256": digest(frozen),
        "audit_code_sha256": digest(Path("reflowbench/passage_audit.py").read_bytes()),
        "documents": documents, "all_scored": totals(documents),
        "common_scored": {"ids": [row["id"] for row in common], "tools": totals(common)},
    })


if __name__ == "__main__":
    main()
