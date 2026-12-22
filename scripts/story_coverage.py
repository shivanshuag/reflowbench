"""Disaggregate a pinned paired replay by the story references' language labels."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re

import pymupdf

from scripts import fresh25_sources, reassess
from scripts.fresh25 import STATES, distribution
from scripts.matrix_run import artifact, ledger
from scripts.prospective20 import report_references
from scripts.reviewed_comparison import digest, read_json, require, write_new
from scripts.semantic_pilot import bind_output
from scripts.transfer56 import SCORED, check_code

ABSTENTIONS = ("refused", "error", "timeout")
OUTCOMES = (*STATES, *ABSTENTIONS)


def language_labels(nodes, languages):
    labels = {}
    for node in nodes:
        identifier = node["id"]
        match = re.fullmatch(r"page-[0-9]+-(.+)", identifier)
        language = match[1] if match else languages[0] if len(languages) == 1 else None
        require(language in languages and identifier not in labels, "Invalid story language or node ID")
        labels[identifier] = language
    return labels


def reference_counts(labels, evidence, languages):
    counted = Counter(labels.values())
    coverage = {}
    exclusions = {key.removesuffix("_excluded_unconfirmed"): count
                  for key, count in evidence.items() if key.endswith("_excluded_unconfirmed")}
    for language in languages:
        direct = evidence.get(f"{language}_pdf_text", 0)
        publisher = evidence.get(f"{language}_linked_edition_page", 0)
        require(direct + publisher == counted[language], f"Reference counts differ for {language}")
        coverage[language] = {"pdf_text": direct, "publisher_only": publisher,
                              "excluded_unconfirmed": exclusions.pop(language, 0)}
    return coverage, exclusions


def reconcile(record, labels, pairs, status, label):
    scored = status in SCORED
    require(status in (*SCORED, *ABSTENTIONS) and pairs.keys() == (labels.keys() if scored else set()),
            f"Verdict inventory differs for {label}")
    for index, stage in enumerate(("before", "after")):
        require(record[stage]["prose"] == distribution(pair[index] for pair in pairs.values()),
                f"Paired {stage} prose counts differ for {label}")
    require(record["unavailable"]["prose"] == len(labels) - len(pairs),
            f"Paired unavailable prose count differs for {label}")
    counts = defaultdict(Counter)
    for identifier, language in labels.items():
        counts[language][pairs[identifier][1] if scored else status] += 1
    return counts


def assess_story(identifier, ref, pdf, labels, tools, runs, ledgers, paired):
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        pages = [page.get_text() for page in document]
    counts = {}
    for tool in tools:
        folder = runs / tool
        record = paired[tool]
        bound, _ = artifact(folder, identifier, ledgers[tool][identifier])
        status = bound["status"]
        label = f"{identifier}/{tool}"
        require(bound == record["artifact"] and status == record["status"],
                f"Paired artifact differs for {label}")
        pairs = {}
        if status in SCORED:
            epub, _ = bind_output(folder, identifier, bound)
            # The paired replay audits every emitted EPUB, even with empty extracted text.
            baseline = reassess.audit_passages(epub, ref["prose"], pages)
            comparisons = reassess.artifact_assessment(epub, status, ref, pages, (baseline, {}))
            pairs, _ = comparisons["prose"]
            bind_output(folder, identifier, bound)
        counts[tool] = reconcile(record, labels, pairs, status, label)
    return counts


def run(selection, lock, paired, sources, runs, paired_sha256):
    data = {key: path.read_bytes() for key, path in
            (("selection", selection), ("lock", lock), ("paired", paired))}
    pins = {key: digest(value) for key, value in data.items()}
    require(pins["paired"] == paired_sha256, "Paired report SHA-256 differs")
    selected, frozen, replay = (read_json(data[key]) for key in ("selection", "lock", "paired"))
    require(replay["input_sha256"]["selection"] == pins["selection"] == frozen["selection_sha256"]
            and replay["input_sha256"]["lock"] == pins["lock"], "Input SHA-256 bindings differ")
    check_code(frozen["scoring_code_sha256"])
    check_code(replay["diagnostic_code_sha256"])
    tools = frozen["converter_versions"]
    require(pymupdf.__version__ == tools["pymupdf"], "PyMuPDF version differs from the lock")
    rows = [row for row in fresh25_sources.selection_rows(selection) if row["source_kind"] == "story"]
    require(rows and digest(selection.read_bytes()) == pins["selection"], "Story selection differs")
    binding = [{"id": row["id"], "sha256": {"pdf": row["pdf_sha256"]}} for row in rows]
    provenance, ledgers = {}, {}
    for tool, version in tools.items():
        provenance[tool], ledgers[tool] = ledger(runs / tool, tool, binding)
        require(provenance[tool]["version"] == version, f"Converter version differs for {tool}")

    documents = {}
    totals = defaultdict(lambda: defaultdict(lambda: {tool: Counter() for tool in tools}))
    for row in rows:
        identifier = row["id"]
        languages = row["languages"]
        pdf = (sources / "pdfs" / f"{identifier}.pdf").read_bytes()
        source = (sources / "sources" / f"{identifier}.{row['source_suffix']}").read_bytes()
        require(digest(pdf) == row["pdf_sha256"] and digest(source) == row["source_sha256"],
                f"Pinned source differs for {identifier}")
        ref = fresh25_sources.reference(row, pdf, source)
        require(not ref["math"] and report_references([row], {identifier: ref})[identifier]
                == frozen["documents"][identifier], f"Pinned reference differs for {identifier}")
        labels = language_labels(ref["prose"], languages)
        coverage, exclusions = reference_counts(labels, ref["evidence"], languages)
        paired_document = replay["documents"][identifier]
        require(paired_document.keys() == tools.keys(), f"Paired tool inventory differs for {identifier}")
        outcomes = assess_story(identifier, ref, pdf, labels, tools, runs, ledgers, paired_document)
        for language, group in coverage.items():
            role = "primary" if language == languages[0] else "companion"
            group["role"] = role
            group["tools"] = {}
            for tool in tools:
                tally = {outcome: outcomes[tool][language][outcome] for outcome in OUTCOMES}
                group["tools"][tool] = tally
                totals[role][language][tool].update(tally)
        documents[identifier] = {"languages": coverage, "excluded_other_languages": exclusions}
    return {"version": 1, "cohort": selected["cohort"], "official": False, "input_sha256": pins,
            "tools": provenance, "documents": documents, "language_totals": totals}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("selection", "lock", "paired", "sources", "runs", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--paired-sha256", required=True)
    args = parser.parse_args()
    write_new(args.output, run(args.selection, args.lock, args.paired, args.sources, args.runs,
                               args.paired_sha256))


if __name__ == "__main__":
    main()
