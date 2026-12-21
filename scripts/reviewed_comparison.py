"""Freeze model-reviewed source bundles and compare two local EPUB output sets."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from reflowbench.editorial import digest, evaluate, load_plan, pdf_page_count, unique_fields

SCOPE = "Independent model review of declared layers"
METRICS = ("raw_metrics", "editorial_metrics")
SIDES = ("baseline", "candidate")
VERIFIED_TRANSCRIPTION = ("source_identity", "reference_transcription", "retention_and_reading_order")


def read_json(data):
    return json.loads(data, object_pairs_hook=unique_fields)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def strings(value):
    return isinstance(value, list) and all(nonblank(item) for item in value)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def write_new(path, value):
    with path.open("xb") as stream:
        stream.write(json_bytes(value))


def pack_paths(args, identifier):
    folder = args.packs / identifier
    paths = {
        "verification": folder / "verification.json",
        "reference": folder / "reference.txt",
        "plan": folder / "plan.json",
        "evidence": folder / "evidence.json",
        "pdf": args.pdfs / f"{identifier}.pdf",
        "editorial_specification": args.specification,
    }
    diagram = folder / "publisher-diagram.pdf"
    if diagram.exists():
        paths["publisher_diagram"] = diagram
    formula_audit = folder / "math-verification.json"
    if formula_audit.exists():
        paths["formula_audit"] = formula_audit
    if args.publisher:
        for label, path in {
            "publisher_html": args.publisher / f"{identifier}.html",
            "publisher_jats": args.publisher / "xml" / f"{identifier}.xml",
        }.items():
            if path.exists():
                paths[label] = path
    return paths


def load_bundle(args, identifier):
    data = {key: path.read_bytes() for key, path in pack_paths(args, identifier).items()}
    hashes = {key: digest(value) for key, value in data.items()}
    review = read_json(data["verification"])
    require(type(review["version"]) is int and review["version"] == 1
            and review["id"] == identifier, "Invalid review version or ID")
    reviewer = review["reviewer"]
    require(reviewer["human"] is False and nonblank(reviewer["role"])
            and nonblank(reviewer["model"]), "Expected an identified model reviewer")
    require(review["reviewed_sha256"] == {key: sha for key, sha in hashes.items()
                                         if key != "verification"}, "Review input hashes differ")
    if "formula_audit" in data:
        audit = read_json(data["formula_audit"])
        audited_keys = ("pdf", "reference", "evidence", "plan", "publisher_jats")
        require(type(audit["version"]) is int and audit["version"] == 1 and audit["id"] == identifier,
                "Invalid formula audit version or ID")
        require(all(key in hashes for key in audited_keys)
                and audit["reviewed_sha256"] == {key: hashes[key] for key in audited_keys},
                "Formula audit input hashes differ")
    plan = read_json(data["plan"])
    _, _, order = load_plan(data["reference"], plan, data["pdf"])
    count = pdf_page_count(plan, data["pdf"])
    pages = review["pages"]
    require(isinstance(pages, list) and all(
        type(page["page"]) is int and strings(page["checked"]) and page["checked"]
        for page in pages), "Expected substantive checks for each page")
    require(sorted(page["page"] for page in pages) == list(range(1, count + 1)),
            "Review pages must cover each PDF page exactly once")
    evidence = read_json(data["evidence"])
    source = evidence["source"]
    pdf = source.get("pdf", source)
    require(evidence["id"] == identifier and evidence["tier"] == plan["tier"]
            and evidence["approval"] is None
            and pdf["sha256"] == hashes["pdf"]
            and evidence["transcription"]["reference_sha256"] == hashes["reference"]
            and evidence["editorial"]["plan_sha256"] == hashes["plan"]
            and evidence["editorial"]["target_order"] == order,
            "Evidence does not bind to an unapproved source bundle")
    require("jats" not in source or source["jats"]["sha256"] == hashes.get("publisher_jats"),
            "Evidence JATS hash differs")
    scopes = review["scope_approvals"]
    require(isinstance(scopes, dict) and scopes and all(
        nonblank(layer) and entry["status"] in {"verified", "withheld", "outside_scope"}
        and nonblank(entry["basis"]) for layer, entry in scopes.items()), "Invalid review scope")
    require(any(entry["status"] == "verified" for entry in scopes.values()),
            "Review must verify at least one declared layer")
    require(strings(review["exceptions"]) and strings(review["disputed_items"]),
            "Invalid exception or dispute list")
    record = {
        "id": identifier, "sha256": hashes, "pages_checked": count,
        "tier": plan["tier"], "reviewer": reviewer,
        "layer_status": {layer: entry["status"] for layer, entry in scopes.items()},
        "exception_count": len(review["exceptions"]), "disputed_item_count": len(review["disputed_items"]),
    }
    return record, data, plan


def output(folder, identifier):
    epub = folder / f"{identifier}.epub"
    refusal = folder / f"{identifier}.refusal.json"
    report = folder / f"{identifier}.report.json"
    log = folder / f"{identifier}.log"
    native = read_json(report.read_bytes()).get("gaveUp") if report.exists() else None
    if epub.exists():
        require(not refusal.exists() and native is None, "Both EPUB and refusal artifacts exist")
        return epub, {"status": "returned", "epub_sha256": digest(epub.read_bytes())}
    if refusal.exists():
        require(native is None, "Multiple refusal declarations exist")
        data = refusal.read_bytes()
        declaration = read_json(data)
        require(declaration["id"] == identifier and declaration["refused"] is True
                and nonblank(declaration["reason"]), "Invalid explicit refusal")
        return None, {"status": "refused", "refusal_sha256": digest(data)}
    require(isinstance(native, dict) and nonblank(native.get("code"))
            and nonblank(native.get("message")) and log.exists(), "Missing EPUB and explicit refusal")
    log_data = log.read_bytes()
    require(any(line.startswith(f"gave up: {native['code']} — ") for line in
                log_data.decode().splitlines()), "Native refusal log disagrees with report")
    return None, {"status": "refused", "report_sha256": digest(report.read_bytes()),
                  "log_sha256": digest(log_data)}


def summary(rows):
    def paired(entries):
        return [row for row in entries if all(row[side]["status"] == "returned" for side in SIDES)]

    verified = [
        row for row in rows if row["disputed_item_count"] == 0
        and all(row["layer_status"].get(layer) == "verified" for layer in VERIFIED_TRANSCRIPTION)
    ]
    bins = {
        "paired": paired(rows),
        "all": rows,
        "verified_transcription_paired": paired(verified),
        "verified_transcription_all": verified,
    }
    result = {}
    for label, entries in bins.items():
        totals = {}
        for side in SIDES:
            counts = Counter(row[side]["status"] for row in entries)
            totals[side] = {"returned": counts["returned"], "refused": counts["refused"]}
            for metric in METRICS:
                measures = [row[side][metric] for row in entries]
                totals[side][metric] = {
                    "edits": sum(item["edits"] for item in measures),
                    "ref_chars": sum(item["ref_chars"] for item in measures),
                    "bounded_documents": sum(item["bounded"] for item in measures),
                    "bounded": any(item["bounded"] for item in measures),
                }
        result[label] = {"documents": len(entries), **totals}
    return result


def frozen_inputs(args):
    frozen = args.manifest.read_bytes()
    require(digest(frozen) == args.freeze_sha256, "Frozen manifest SHA-256 differs")
    manifest = read_json(frozen)
    require(manifest["version"] == 1 and manifest["status"] == SCOPE
            and manifest["official"] is False, "Invalid frozen manifest")
    records = manifest["documents"]
    ids = [item["id"] for item in records]
    require(ids and len(set(ids)) == len(ids)
            and all(re.fullmatch(r"[a-z0-9][a-z0-9-]*", item) for item in ids),
            "Invalid frozen document IDs")
    bundles = [load_bundle(args, identifier) for identifier in ids]
    require([item[0] for item in bundles] == records, "Frozen source bundle differs")
    outputs = [[output(directory, identifier) for directory in (args.baseline, args.candidate)]
               for identifier in ids]
    return bundles, outputs


def compare_bundle(record, data, plan, tools):
    report = evaluate(data["reference"], plan, *(item[0] for item in tools), pdf=data["pdf"])
    row = {key: value for key, value in record.items() if key != "reviewer"}
    for side, (_, artifact) in zip(SIDES, tools, strict=True):
        details = report[side]
        require(details["epub_sha256"] == artifact.get("epub_sha256"),
                "An EPUB changed during comparison")
        row[side] = {**artifact, **{
            metric: {key: details[metric][key] for key in ("edits", "ref_chars", "bounded")}
            for metric in METRICS
        }, "element_status_counts": dict(Counter(
            item["status"] for item in details["elements"].values())),
            "unexplained_spans": len(details["unexplained_spans"])}
    return row, report


def run(args):
    if args.command == "freeze":
        require(len(set(args.ids)) == len(args.ids), "Expected unique document IDs")
        require(all(re.fullmatch(r"[a-z0-9][a-z0-9-]*", item) for item in args.ids),
                "Invalid document ID")
        records = [load_bundle(args, identifier)[0] for identifier in args.ids]
        manifest = {"version": 1, "status": SCOPE, "official": False, "documents": records}
        write_new(args.manifest, manifest)
        print(digest(json_bytes(manifest)))
        return
    bundles, outputs = frozen_inputs(args)
    records = [record for record, _, _ in bundles]
    if args.public:
        require(not args.public.exists(), "Choose a new public report path")
    args.out.mkdir(parents=True, exist_ok=False)
    rows = []
    for (record, data, plan), tools in zip(bundles, outputs, strict=True):
        identifier = record["id"]
        row, report = compare_bundle(record, data, plan, tools)
        report["annotations_sha256"] = record["sha256"]["plan"]
        folder = args.out / identifier
        folder.mkdir()
        write_new(folder / "editorial.json", report)
        rows.append(row)
    result = {
        "version": 1, "status": SCOPE, "official": False, "freeze_sha256": args.freeze_sha256,
        "tools": {"baseline": args.baseline_version, "candidate": args.candidate_version},
        "reviewer_model_count": len({record["reviewer"]["model"] for record in records}),
        "refusal_treatment": "Full reference deletion in all bin",
        "math_treatment": "Literal linearized notation proxy",
        "bins": summary(rows), "documents": rows,
    }
    write_new(args.out / "summary.json", result)
    if args.public:
        write_new(args.public, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packs", required=True, type=Path)
    parser.add_argument("--pdfs", required=True, type=Path)
    parser.add_argument("--publisher", type=Path, help="Publisher HTML directory with xml/ for JATS")
    parser.add_argument("--specification", default=Path("docs/ideal-epub.md"), type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("ids", nargs="+")
    compare = commands.add_parser("compare")
    for option in ("baseline", "candidate", "out", "public"):
        compare.add_argument(f"--{option}", type=Path, required=option != "public")
    for option in ("baseline-version", "candidate-version", "freeze-sha256"):
        compare.add_argument(f"--{option}", required=True)
    args = parser.parse_args()
    try:
        run(args)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError,
            ParseError, BadZipFile) as exc:
        parser.exit(1, f"Reviewed comparison failed: {exc}\n")


if __name__ == "__main__":
    main()
