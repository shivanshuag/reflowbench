"""Score local EPUB artifacts against the frozen model-reviewed semantic pilot."""

import argparse
from collections import Counter
from pathlib import Path

from reflowbench.semantic_reference import read, verify_frozen
from scripts.reviewed_comparison import output, require, write_new

TOOLS = ("calibre", "vermicell", "pymupdf")
METRICS = ("notes", "headings", "toc", "main_order")
REVIEW_FIELDS = {
    "items": ("accepted", "rejected", "deferred"),
    "author_only": ("confirmed", "deferred"),
    "uncertainties": ("resolved", "deferred"),
}


def checked_json(path, expected, field):
    document, actual = read(path)
    require(actual == expected, f"{field} SHA-256 differs")
    return document


def review_counts(decisions):
    result = {}
    for key, statuses in REVIEW_FIELDS.items():
        counts = Counter(row["status"] for row in decisions[key].values())
        result[key] = {status: counts[status] for status in statuses}
    result["changes"] = len(decisions["changes"])
    return result


def matrix_documents(path):
    matrix, sha256 = read(path)
    require(matrix["version"] == 1 and matrix["official"] is False, "Invalid matrix")
    rows = matrix["documents"]
    indexed = {row["id"]: row for row in rows}
    require(len(indexed) == len(rows) == matrix["document_count"], "Invalid matrix document IDs")
    return indexed, sha256


def bind_output(folder, identifier, expected):
    epub, artifact = output(folder, identifier)
    if expected["status"] == "empty":
        require(epub is not None, f"Missing empty EPUB for {identifier}")
        artifact["status"] = "empty"
    require(artifact == expected, f"Matrix artifact pin differs for {folder.name}/{identifier}")
    return epub, artifact


def aggregate(values):
    """Sum numeric observations and recompute ratios from pooled counts."""
    first = values[0]
    if isinstance(first, dict):
        require(all(item.keys() == first.keys() for item in values), "Inconsistent score fields")
        order_fields = {"matched", "comparable", "eligible", "reference_edges", "accuracy", "coverage"}
        if first.keys() == order_fields:
            pooled = {key: sum(item[key] for item in values)
                      for key in ("matched", "comparable", "eligible", "reference_edges")}
            pooled["accuracy"] = pooled["matched"] / pooled["comparable"] if pooled["comparable"] else None
            pooled["coverage"] = pooled["comparable"] / pooled["eligible"] if pooled["eligible"] else None
            return pooled
        if {"matched", "expected", "recall"} <= first.keys():
            pooled = {key: sum(item[key] for item in values) for key in first
                      if key not in {"recall", "precision"}}
            pooled["recall"] = pooled["matched"] / pooled["expected"] if pooled["expected"] else None
            if "precision" in first:
                pooled["precision"] = pooled["matched"] / pooled["actual"] if pooled["actual"] else None
            return pooled
        return {key: aggregate([item[key] for item in values]) for key in first}
    require(all(type(value) is int for value in values), "Expected a public count")
    return sum(values)


def score_document(args, identifier, pins, matrix, score_epub):
    source = matrix["source_sha256"]
    require(all(pins[f"{key}_sha256"] == source[key]
                for key in ("pdf", "reference", "plan", "evidence")),
            f"Matrix source pins differ for {identifier}")
    graph = checked_json(args.root / "final" / f"{identifier}.json", pins["final_sha256"],
                         "Final graph")
    decisions = checked_json(args.root / "decisions" / f"{identifier}.json",
                             pins["decisions_sha256"], "Adjudication")
    tools = {}
    for name in TOOLS:
        folder = args.runs / name
        expected = matrix["tools"][name]["artifact"]
        epub, artifact = bind_output(folder, identifier, expected)
        status = "refused" if epub is None else "unresolved_reference"
        result = {"artifact": artifact, "score_status": status}
        if epub is not None and (pins["resolved"] or args.exploratory):
            score = score_epub(epub, graph, reference_state=pins, exploratory=args.exploratory)
            result["score_status"] = score["status"]
            if score["status"] in {"scored", "exploratory"}:
                metrics = {key: score[key] for key in METRICS}
                aggregate([metrics])
                field = "metrics" if score["status"] == "scored" else "exploratory_metrics"
                result[field] = metrics
            bind_output(folder, identifier, expected)
        tools[name] = result
    return {"id": identifier, "reference": pins, "review": review_counts(decisions), "tools": tools}


def summarize(rows, name):
    records = [row["tools"][name] for row in rows]
    counts = Counter(record["artifact"]["status"] for record in records)
    score_counts = Counter(record["score_status"] for record in records)
    scores = [record["metrics"] for record in records if "metrics" in record]
    return {"statuses": {key: counts[key] for key in ("returned", "empty", "refused")},
            "score_statuses": dict(score_counts), "scored_documents": len(scores),
            "metrics": aggregate(scores) if scores else None}


def run(args):
    from reflowbench.semantic_score import score_epub

    freeze = args.root / "freeze.json"
    expected = checked_json(freeze, args.freeze_sha256, "Freeze")
    manifest = verify_frozen(args.root, args.pdf_root, args.packs_root)
    require(expected == manifest, "Freeze changed during verification")
    matrix, matrix_hash = matrix_documents(args.matrix)
    rows = [score_document(args, identifier, pins, matrix[identifier], score_epub)
            for identifier, pins in manifest["documents"].items()]
    common = [row for row in rows if all("metrics" in row["tools"][name] for name in TOOLS)]
    write_new(args.out, {
        "version": 1, "official": False, "freeze_sha256": args.freeze_sha256,
        "seal_sha256": manifest["seal_sha256"], "matrix_sha256": matrix_hash,
        "document_count": len(rows), "resolved_documents": sum(
            row["reference"]["resolved"] for row in rows),
        "review": aggregate([row["review"] for row in rows]),
        "documents": rows,
        "all": {name: summarize(rows, name) for name in TOOLS},
        "common_scored": {name: summarize(common, name) for name in TOOLS},
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name, default in {
        "root": "work/semantic5", "pdf-root": "work/review-02/candidates/pdfs",
        "packs-root": "work/pilot50/packs", "matrix": "docs/matrix50.json",
    }.items():
        parser.add_argument(f"--{name}", type=Path, default=Path(default))
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--exploratory", action="store_true",
                        help="Include provisional per-document scores outside the pooled totals")
    try:
        run(parser.parse_args())
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        parser.exit(1, f"Semantic pilot failed: {error}\n")


if __name__ == "__main__":
    main()
