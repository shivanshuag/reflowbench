"""Replay opt-in prose and inline math checks against both frozen cohorts."""

import argparse
from collections import Counter
from pathlib import Path

import pymupdf

from reflowbench.math_reassessment import reassess_inline_math
from reflowbench.passage_audit import audit_passages
from reflowbench.prose_reassessment import reassess_passages
from reflowbench import math_reassessment, prose_reassessment
from scripts import fresh25_sources, math_transfer, prospective20
from scripts.calibration_controls import joint_math_verdict
from scripts.dense_math import AXES
from scripts.fresh_run import VERSIONS
from scripts.fresh25 import STATES, VERDICT, distribution
from scripts.reviewed_comparison import digest, require, write_new
from scripts.semantic_pilot import bind_output, checked_json

DOCS = Path(__file__).resolve().parents[1] / "docs"
TOOLS = prospective20.TOOLS
PINS = {
    "fresh25": "20c9bc30e63c6cfd41f9fc13a2be5d6fe87f2c0f927a85ffb5bd3f39452c2b83",
    "fresh25-lock": "88432f42f7783696f98184ce5f2a9349792dacb8efabe39b18fa446a6e7ce9b5",
    "fresh25-review": "f66130683f2f62337b47615015168072e1db2d30b39fe10f8b2f4677ea832439",
    "prospective20": "0cfbc989407d16071e3c99c2301c00853d1ef7c21c63f7bbdd79d6494f263196",
    "prospective20-lock": "bc5794a3945f0c840dd78d6aa632049dc6d3d771f8d2a7e39253e5a3b3752731",
    "passage-audit20": "84771b6a8a40431e1ede9189138c337d50339abf3da478690cf635c3c543b917",
    "dense-math20": "6e894386e9ec38df4a585327f6f75b3611d8a977425fe8427a63220d71f4eaf5",
}
METRICS = ("prose", *(f"inline_math_{axis}" for axis in AXES))


def identity(row):
    return tuple(row[key] for key in ("axis", "tool", "document_id", "obligation_id"))


def select_changes(changes, reviewed):
    """Draw one changed obligation per transition across the two cohorts."""
    excluded = {identity(row) for row in reviewed}
    selected = {}
    for row in changes:
        key = identity(row)
        if key in excluded:
            continue
        group = row["axis"], row["before"], row["after"]
        rank = digest("|".join(("rb52", *key)).encode("utf-8"))
        if group not in selected or rank < selected[group]["sha256"]:
            selected[group] = {**row, "sha256": rank}
    return [selected[group] for group in sorted(selected)]


def transitions(before, after, *, verdict):
    require(before.keys() == after.keys(), "Reassessment changed the obligation inventory")
    pairs = {key: (verdict(old), verdict(after[key])) for key, old in before.items()}
    require(all(old in STATES and new in STATES for old, new in pairs.values()), "Invalid verdict")
    require(all(old != "passed" or new == "passed" for old, new in pairs.values()),
            "Reassessment removed an existing pass")
    return pairs


def aggregate(records, ids):
    totals = {}
    for tool in TOOLS:
        applicable = [records[identifier][tool] for identifier in ids]
        totals[tool] = {}
        for metric in METRICS:
            totals[tool][metric] = {
                side: {field: sum(row[side][metric][field] for row in applicable)
                       for field in ("expected", *STATES)}
                for side in ("before", "after")
            }
            totals[tool][metric]["unavailable"] = sum(row["unavailable"][metric] for row in applicable)
    return totals


def reference_inputs(name, root, frozen, lock):
    selection = DOCS / f"{name}-selection.json"
    require(digest(selection.read_bytes()) == lock["selection_sha256"] == frozen["selection_sha256"],
            f"Selection SHA-256 differs for {name}")
    require(frozen["reference_lock_sha256"] == PINS[f"{name}-lock"],
            f"Reference lock SHA-256 differs for {name}")
    load = fresh25_sources.load_references if name == "fresh25" else prospective20.load_references
    rows, references = load(selection, root)
    proof = prospective20.report_references(rows, references)
    published = {row["id"]: row for row in frozen["documents"]}
    require(proof == lock["documents"] == {key: row["reference"] for key, row in published.items()}
            and len(published) == len(frozen["documents"]), f"Reference inventory differs for {name}")
    return rows, references, published


def baseline_fresh(epub, scores, ref, pages, status):
    if status == "empty":
        passages = {node["id"]: {"literal": "unknown", "audit": "unknown"} for node in ref["prose"]}
        slots = {}
    else:
        passages = audit_passages(epub, ref["prose"], pages)
        slots = math_transfer.assess(epub, ref["math"], meaning_diagnostics=True)["slots"] if ref["math"] else {}
    counts = {"prose": distribution(row["audit"] for row in passages.values())}
    counts.update({f"inline_math_{axis}": distribution(VERDICT[row["after"][axis]] for row in slots.values())
                   for axis in AXES})
    literal = distribution(row["literal"] for row in passages.values())
    require(all(scores[metric] == counts[metric] for metric in METRICS)
            and all(scores["literal"][key] == value for key, value in literal.items()),
            "Fresh25 check differs from frozen scores")
    return passages, slots


def baseline_previous(epub_pin, prose_doc, math_doc, expected_ref, tool):
    prose = prose_doc["tools"][tool]
    require(prose["epub_sha256"] == epub_pin
            and prose_doc["reference_sha256"] == expected_ref["reference_sha256"]
            and prose_doc["pdf_sha256"] == expected_ref["pdf_sha256"],
            "Published passage audit pin differs")
    slots = {}
    if math_doc is not None:
        math = math_doc["tools"][tool]
        require(math["epub_sha256"] == epub_pin and math_doc["reference"] == expected_ref,
                "Published dense math pin differs")
        slots = math["slots"]
    return prose["passages"], slots


def artifact_assessment(epub, status, ref, pages, before):
    passages, slots = before
    require(passages.keys() == {node["id"] for node in ref["prose"]}
            and slots.keys() == {node["id"] for node in ref["math"] if node["kind"] == "inline-math"},
            "Baseline obligation inventory differs")
    if status == "empty":
        new_prose, new_math = passages, slots
    else:
        new_prose = reassess_passages(epub, ref["prose"], pages, baseline=passages)
        new_math = reassess_inline_math(epub, ref["math"], slots)
    require(all(row["after"]["joint"] is joint_math_verdict(row["after"]) for row in new_math.values()),
            "Inline math components do not agree with the joint verdict")
    reviews = {"prose": (transitions(passages, new_prose, verdict=lambda row: row["audit"]), new_prose)}
    for axis in AXES:
        metric = f"inline_math_{axis}"
        pairs = transitions(slots, new_math, verdict=lambda row: VERDICT[row["after"][axis]])
        reviews[metric] = pairs, new_math
    return reviews


def replay(name, root, runs, artifacts, reviewed):
    frozen, lock = artifacts[name], artifacts[f"{name}-lock"]
    rows, references, published = reference_inputs(name, root, frozen, lock)
    previous_prose = previous_math = {}
    if name == "prospective20":
        passage_report = artifacts["passage-audit20"]
        math_report = artifacts["dense-math20"]
        require(passage_report["frozen_scores_sha256"] == math_report["frozen_results_sha256"] == PINS[name]
                and passage_report["reference_lock_sha256"] == PINS[f"{name}-lock"]
                and passage_report["selection_sha256"] == math_report["selection_sha256"] == lock["selection_sha256"],
                "Published previous baselines differ from frozen provenance")
        previous_prose = {row["id"]: row for row in passage_report["documents"]}
        previous_math = math_report["documents"]
        require(previous_prose.keys() == references.keys()
                and previous_math.keys() == {key for key, proof in lock["documents"].items() if proof["inline_math"]},
                "Published previous baseline inventory differs")

    records, changes, examined = {}, [], {}
    for source in rows:
        identifier = source["id"]
        ref = references[identifier]
        pdf = (root / "pdfs" / f"{identifier}.pdf").read_bytes()
        require(digest(pdf) == source["pdf_sha256"], f"PDF changed for {identifier}")
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            pages = [page.get_text() for page in document]
        records[identifier] = {}
        for tool in TOOLS:
            frozen_tool = published[identifier]["tools"][tool]
            artifact = frozen_tool["artifact"]
            status = artifact["status"]
            epub, _ = bind_output(runs / tool, identifier, artifact)
            report = {"status": status, "artifact": artifact, "before": {}, "after": {}, "unavailable": {}}
            records[identifier][tool] = report
            assessments = {}
            if epub is not None:
                if name == "fresh25":
                    before = baseline_fresh(epub, frozen_tool["scores"], ref, pages, status)
                else:
                    before = baseline_previous(artifact["epub_sha256"], previous_prose[identifier],
                                               previous_math.get(identifier), lock["documents"][identifier], tool)
                assessments = artifact_assessment(epub, status, ref, pages, before)
                bind_output(runs / tool, identifier, artifact)
            for metric in METRICS:
                pairs, evidence = assessments.get(metric, ({}, {}))
                report["before"][metric] = distribution(old for old, _ in pairs.values())
                report["after"][metric] = distribution(new for _, new in pairs.values())
                inventory = lock["documents"][identifier]["prose" if metric == "prose" else "inline_math"]
                report["unavailable"][metric] = inventory - len(pairs)
                if metric not in {"prose", "inline_math_joint"}:
                    continue
                axis = "prose" if metric == "prose" else "inline_math"
                for key, (old, new) in pairs.items():
                    case = {"cohort": name, "axis": axis, "tool": tool, "document_id": identifier,
                            "obligation_id": key, "before": old, "after": new}
                    if old != new:
                        reason = evidence[key]["evidence"]
                        case["evidence"] = reason["status"] if isinstance(reason, dict) else reason
                        changes.append(case)
                    if identity(case) in reviewed:
                        reviewed_case = reviewed[identity(case)]
                        require(reviewed_case["verdict"] == old, "Reviewed case baseline differs")
                        examined[identity(case)] = {**case, "review": reviewed_case["status"]}
    common = [key for key, item in records.items() if all(item[tool]["status"] != "refused" for tool in TOOLS)]
    require(common == frozen["common_scored"]["ids"], f"Common EPUB set differs for {name}")
    return {
        "documents": records,
        "all": aggregate(records, records),
        "common": {"ids": common, "tools": aggregate(records, common)},
        "changes": changes,
    }, examined


def run(sources, runs, previous):
    require(pymupdf.__version__ == VERSIONS["pymupdf"], f"Expected PyMuPDF {VERSIONS['pymupdf']}")
    artifacts = {key: checked_json(DOCS / f"{key}.json", pin, key) for key, pin in PINS.items()}
    reviewed = {identity(row): row for row in artifacts["fresh25-review"]["cases"]}
    require(len(reviewed) == 17, "Reviewed case inventory differs")
    fresh, examined = replay("fresh25", sources, runs, artifacts, reviewed)
    earlier, _ = replay("prospective20", previous, previous, artifacts, {})
    require(examined.keys() == reviewed.keys(), "Some previously reviewed cases were not replayed")
    review_cases = [examined[key] for key in sorted(examined)]
    expected = {"preserved": "passed", "damaged": "failed"}
    outcomes = Counter("unresolved" if row["after"] == "unknown" else
                       "agrees" if row["after"] == expected.get(row["review"]) else "disagrees"
                       for row in review_cases)
    return {
        "version": 1, "official": False, "pinned_reports_sha256": PINS,
        "reassessment_code_sha256": {
            name: digest(Path(path).read_bytes()) for name, path in
            (("scripts.reassess", __file__), ("reflowbench.math_reassessment", math_reassessment.__file__),
             ("reflowbench.prose_reassessment", prose_reassessment.__file__))
        },
        "cohorts": {"fresh25": fresh, "prospective20": earlier},
        "prior_review": {"cases": review_cases, "counts": {key: outcomes[key]
                         for key in ("agrees", "disagrees", "unresolved")}},
        "change_sample": select_changes(fresh["changes"] + earlier["changes"], review_cases),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("sources", "runs", "previous", "out"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    args = parser.parse_args()
    write_new(args.out, run(args.sources, args.runs, args.previous))


if __name__ == "__main__":
    main()
