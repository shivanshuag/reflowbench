"""Freeze, convert and score the prospective 25-document cohort."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import secrets
import sys

import pymupdf

from reflowbench.passage_audit import audit_passages
from reflowbench.reading_flow import score_flow
from reflowbench.reading_text import score_text
from scripts import math_transfer
from scripts.dense_math import AXES
from scripts.fresh_run import VERSIONS, run_engine
from scripts.matrix_run import STATUSES, artifact, ledger
from scripts.prospective20 import TOOLS, order_edges, report_references
from scripts.prospective_convert import converter_commands
from scripts.reviewed_comparison import digest, json_bytes, read_json, require, write_new
from scripts.semantic_pilot import bind_output


STATES = ("passed", "failed", "unknown")
VERDICT = {True: "passed", False: "failed", None: "unknown"}
METRICS = ("literal", "prose", "flow", *(f"inline_math_{axis}" for axis in AXES))
SAMPLE_PROTOCOL = {
    "seed": "reflowbench-fresh25-audit-v1",
    "axes": {"prose": "PDF-attested prose audit", "inline_math": "strict joint after dense matching"},
    "stratification": ["axis", "tool", "verdict"],
    "selection": "Lowest SHA-256 rank of seed, axis, tool, verdict, document ID and obligation ID",
    "per_cell": 1,
}


def frozen_inputs(selection, root):
    from scripts.fresh25_sources import load_references

    selection_hash = digest(selection.read_bytes())
    require(pymupdf.__version__ == VERSIONS["pymupdf"], f"Expected PyMuPDF {VERSIONS['pymupdf']}")
    rows, references = load_references(selection, root)
    require(digest(selection.read_bytes()) == selection_hash, "Selection changed during verification")
    identifiers = {row["id"] for row in rows}
    require(len(rows) == len(identifiers) == 25 and identifiers == references.keys(),
            "Expected 25 distinct frozen documents with references")
    code = math_transfer.scoring_code()
    code["scripts.fresh25"] = digest(Path(__file__).read_bytes())
    code["scripts.local_tools"] = digest(Path(__file__).with_name("local_tools.py").read_bytes())
    lock = {
        "version": 1,
        "official": False,
        "selection_sha256": selection_hash,
        "documents": report_references(rows, references),
        "converter_versions": VERSIONS,
        "scoring_code_sha256": code,
        "audit_protocol": SAMPLE_PROTOCOL,
    }
    return rows, references, lock


def convert(args, rows):
    commands = converter_commands(args.calibre, args.vermicell_repo)
    adapter = Path(__file__).resolve().with_name("local_tools.py")
    commands["pymupdf"] = [sys.executable, str(adapter), "pymupdf", "{input}", "{output}"]
    args.runs.mkdir(parents=True, exist_ok=True)
    require(not any(args.runs.iterdir()), "Converter output directory must be empty")
    inputs = [{"id": row["id"], "source_sha256": {"pdf": row["pdf_sha256"]}} for row in rows]
    with ThreadPoolExecutor(max_workers=len(TOOLS)) as pool:
        jobs = [pool.submit(run_engine, tool, commands[tool], args.runs, args.root / "pdfs", inputs,
                            continue_on_failure=True)
                for tool in TOOLS]
        for job in jobs:
            job.result()


def distribution(statuses):
    counts = Counter(statuses)
    require(counts.keys() <= set(STATES), "Invalid obligation verdict")
    return {"expected": counts.total(), **{state: counts[state] for state in STATES}}


def assess(epub, reference, pages):
    nodes = reference["prose"]
    graph = {"nodes": nodes, "order": order_edges(nodes)}
    policies = {node["id"]: {"occurrences": 1, "representations": ["text"], "severity": "major",
                             "transforms": []} for node in nodes}
    literal = score_text(epub, graph, {"policies": policies})
    passages = audit_passages(epub, nodes, pages)
    literal_counts = distribution(passage["literal"] for passage in passages.values())
    require(all(literal[key] == count for key, count in literal_counts.items()),
            "Passage audit differs from literal prose replay")
    flow = score_flow(epub, graph)
    math = math_transfer.assess(epub, reference["math"], meaning_diagnostics=True)
    scores = {
        "literal": {**literal_counts, "surplus_candidates": literal["surplus_candidates"]},
        "prose": distribution(passage["audit"] for passage in passages.values()),
        "flow": flow,
        **{f"inline_math_{axis}": distribution(VERDICT[slot["after"][axis]]
                                               for slot in math["slots"].values())
           for axis in AXES},
    }
    obligation_ids = {
        "prose": {key: item["audit"] for key, item in passages.items()},
        "inline_math": {key: VERDICT[item["after"]["joint"]] for key, item in math["slots"].items()},
    }
    result = {
        "scores": scores,
        "prose_evidence": dict(Counter(item["evidence"] for item in passages.values() if "evidence" in item)),
        "dense_math": {key: math[key] for key in ("transitions", "groups")},
        "meaning": dict(Counter(item["status"] for item in math.get("meaning", {}).values())),
    }
    return result, obligation_ids


def add_coverage(record, reference):
    expected = {
        key: reference["inline_math" if key.startswith("inline_math_") else "prose"]
        for key in METRICS
    }
    record["coverage"] = {}
    for key, total in expected.items():
        scored = record.get("scores", {}).get(key, {})
        require(not scored or scored["expected"] == total, f"Reference inventory differs for {key}")
        evaluated = scored.get("expected", 0)
        judged = scored.get("passed", 0) + scored.get("failed", 0)
        record["coverage"][key] = {"eligible": total, "evaluated": evaluated, "judged": judged,
                                    "unavailable": total - evaluated}


def summarize(documents, tool):
    counts = Counter()
    scores = {key: Counter(dict.fromkeys(("expected", *STATES), 0)) for key in METRICS}
    coverage = {key: Counter(dict.fromkeys(("eligible", "evaluated", "judged", "unavailable"), 0))
                for key in METRICS}
    refusals = []
    prose_evidence, meaning = Counter(), Counter()
    for document in documents:
        record = document["tools"][tool]
        status = record["artifact"]["status"]
        counts[status] += 1
        if status == "refused":
            refusals.append(document["id"])
        for key, metric in record.get("scores", {}).items():
            scores[key].update(metric)
        for key, metric in record["coverage"].items():
            coverage[key].update(metric)
        prose_evidence.update(record.get("prose_evidence", {}))
        meaning.update(record.get("meaning", {}))
    return {
        "document_statuses": {key: counts[key] for key in STATUSES},
        "scored_documents": counts["returned"] + counts["empty"],
        "refusal_ids": refusals,
        "scores": scores,
        "coverage": coverage,
        "prose_evidence": prose_evidence,
        "meaning": meaning,
    }


def audit_sample(population):
    """Select one distinct tool/document/obligation in each populated audit cell."""
    cells = {}
    for axis in SAMPLE_PROTOCOL["axes"]:
        for tool in TOOLS:
            for state in STATES:
                cells[axis, tool, state] = set()
    for axis, tool, state, document, obligation in population:
        cells[axis, tool, state].add((document, obligation))
    result = []
    for (axis, tool, state), candidates in cells.items():
        cell = {"axis": axis, "tool": tool, "verdict": state, "population": len(candidates)}
        if candidates:
            def rank(candidate):
                value = (SAMPLE_PROTOCOL["seed"], axis, tool, state, *candidate)
                return digest(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()), candidate

            document, obligation = min(candidates, key=rank)
            cell["document_id"] = document
            cell["obligation_id"] = obligation
        result.append(cell)
    return result


def score(runs, source_root, rows, references, proof):
    records = [{"id": row["id"], "sha256": {"pdf": row["pdf_sha256"]}} for row in rows]
    provenances, ledgers = {}, {}
    for tool in TOOLS:
        provenances[tool], ledgers[tool] = ledger(runs / tool, tool, records)
        require(provenances[tool]["version"] == VERSIONS[tool], f"Unexpected version for {tool}")
    documents, population = [], []
    for row in rows:
        identifier = row["id"]
        pdf = (source_root / "pdfs" / f"{identifier}.pdf").read_bytes()
        require(digest(pdf) == row["pdf_sha256"], f"Pinned PDF differs for {identifier}")
        with pymupdf.open(stream=pdf, filetype="pdf") as source:
            pages = [page.get_text() for page in source]
        tools = {}
        for tool in TOOLS:
            folder = runs / tool
            pin, _ = artifact(folder, identifier, ledgers[tool][identifier])
            outcome = {"artifact": pin}
            if pin["status"] in {"empty", "returned"}:
                epub, _ = bind_output(folder, identifier, pin)
                result, obligations = assess(epub, references[identifier], pages)
                bind_output(folder, identifier, pin)
                outcome.update(result)
                population.extend((axis, tool, status, identifier, key)
                                  for axis, items in obligations.items() for key, status in items.items())
            add_coverage(outcome, proof[identifier])
            tools[tool] = outcome
        documents.append({"id": identifier, "stratum": row["stratum"],
                          "reference": proof[identifier], "tools": tools})
    for tool in TOOLS:
        require(digest((runs / tool / "run.jsonl").read_bytes()) == provenances[tool]["ledger_sha256"],
                f"Ledger changed during scoring for {tool}")
    common = [document for document in documents if
              all("scores" in document["tools"][tool] for tool in TOOLS)]
    strata = dict.fromkeys(row["stratum"] for row in rows)
    for stratum in strata:
        members = [document for document in documents if document["stratum"] == stratum]
        strata[stratum] = {"ids": [document["id"] for document in members],
                           "tools": {tool: summarize(members, tool) for tool in TOOLS}}
    return {
        "version": 1,
        "official": False,
        "tools": provenances,
        "documents": documents,
        "all_documents": {tool: summarize(documents, tool) for tool in TOOLS},
        "common_scored": {"ids": [document["id"] for document in common],
                          "tools": {tool: summarize(common, tool) for tool in TOOLS}},
        "strata": strata,
    }, audit_sample(population)


def absolute_path(value):
    return Path(value).resolve()


def write_blind_review(directory, key_path, runs, report, cells, references):
    """Copy the frozen EPUB bytes under random aliases for local excerpt extraction."""
    artifacts = {row["id"]: row["tools"] for row in report["documents"]}
    private_key, cases = {}, {}
    directory.mkdir()
    for cell in cells:
        if not cell["population"]:
            continue
        document, obligation = cell["document_id"], cell["obligation_id"]
        tool, axis = cell["tool"], cell["axis"]
        code = secrets.token_hex(12)
        require(code not in cases, "Duplicate review alias")
        filename = f"{code}.epub"
        data = (runs / tool / f"{document}.epub").read_bytes()
        require(digest(data) == artifacts[document][tool]["artifact"]["epub_sha256"],
                f"EPUB changed before review copy for {tool}/{document}")
        with (directory / filename).open("xb") as stream:
            stream.write(data)
        nodes = {node["id"]: node for node in references[document]["prose" if axis == "prose" else "math"]}
        reference = nodes[obligation]
        cases[code] = {"axis": axis, "document_id": document, "obligation_id": obligation,
                       "epub": filename, "reference": reference}
        if axis == "inline_math":
            cases[code]["paragraph"] = nodes[reference["anchor"]]
        private_key[code] = cell
    write_new(directory / "index.json", {"cases": cases})
    write_new(key_path, {"cases": private_key})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=absolute_path, default=Path("docs/fresh25-selection.json"))
    parser.add_argument("--root", type=absolute_path, required=True, help="Pinned PDF and publisher source root")
    actions = parser.add_subparsers(dest="action", required=True)
    freeze_parser = actions.add_parser("freeze")
    freeze_parser.add_argument("--out", type=absolute_path, required=True)
    convert_parser = actions.add_parser("convert")
    score_parser = actions.add_parser("score")
    for action in (convert_parser, score_parser):
        action.add_argument("--runs", required=True, type=absolute_path)
        action.add_argument("--lock", required=True, type=absolute_path)
        action.add_argument("--lock-sha256", required=True)
    for name in ("calibre", "vermicell-repo"):
        convert_parser.add_argument(f"--{name}", required=True, type=absolute_path)
    score_parser.add_argument("--out", required=True, type=absolute_path)
    score_parser.add_argument("--audit-out", required=True, type=absolute_path)
    score_parser.add_argument("--review-dir", type=absolute_path)
    score_parser.add_argument("--review-key", type=absolute_path)
    args = parser.parse_args()

    rows, references, lock = frozen_inputs(args.selection, args.root)
    if args.action == "freeze":
        write_new(args.out, lock)
        return
    data = args.lock.read_bytes()
    lock_hash = digest(data)
    require(lock_hash == args.lock_sha256 and read_json(data) == lock,
            "Selection, references or scorer differ from the pinned lock")
    if args.action == "convert":
        convert(args, rows)
        require(frozen_inputs(args.selection, args.root)[2] == lock, "Frozen inputs changed during conversion")
        return
    require((args.review_dir is None) == (args.review_key is None),
            "A blinded review needs both a review directory and a private key path")
    paths = [args.out, args.audit_out]
    if args.review_dir is not None:
        require(all(not path.is_relative_to(args.review_dir)
                    for path in (*paths, args.review_key)),
                "Scores, audit results and review key must lie outside the blind review directory")
        paths.extend((args.review_dir, args.review_key))
    require(len(set(paths)) == len(paths) and not any(path.exists() for path in paths),
            "Output paths must be distinct and new")
    report, cells = score(args.runs, args.root, rows, references, lock["documents"])
    require(frozen_inputs(args.selection, args.root)[2] == lock, "Frozen inputs changed during scoring")
    report.update(selection_sha256=lock["selection_sha256"], reference_lock_sha256=lock_hash)
    write_new(args.out, report)
    write_new(args.audit_out, {"version": 1, "official": False, "reference_lock_sha256": lock_hash,
                               "scores_sha256": digest(json_bytes(report)), "protocol": SAMPLE_PROTOCOL,
                               "cells": cells})
    if args.review_dir is not None:
        write_blind_review(args.review_dir, args.review_key, args.runs, report, cells, references)


if __name__ == "__main__":
    main()
