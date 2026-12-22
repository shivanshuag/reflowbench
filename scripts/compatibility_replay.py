"""Replay supplementary standalone µ/μ prose evidence against the pinned Round 56 comparison."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

import pymupdf

from reflowbench import prose_compatibility
from reflowbench.passage_audit import audit_passages
from reflowbench.prose_reassessment import reassess_passages
from scripts import fresh25, reassess, transfer56
from scripts.matrix_run import artifact, ledger
from scripts.reviewed_comparison import digest, read_json, require, write_new
from scripts.semantic_pilot import bind_output


def check_counts(paired, records, rows, frozen):
    common = [row["id"] for row in rows if all(
        item["status"] in transfer56.SCORED for item in records[row["id"]].values()
    )]
    require(len(common) == len(paired["common"]["ids"])
            and set(common) == set(paired["common"]["ids"]), "Common scored inventory differs")
    require(reassess.aggregate(records, records) == paired["all"]
            and reassess.aggregate(records, common) == paired["common"]["tools"],
            "Frozen paired totals differ")
    for identifier, document in records.items():
        for tool, item in document.items():
            for metric in reassess.METRICS:
                axis = "prose" if metric == "prose" else "inline_math"
                for side in ("before", "after"):
                    counts = item[side][metric]
                    require(counts["expected"] == sum(counts[state] for state in fresh25.STATES)
                            and counts["expected"] + item["unavailable"][metric]
                            == frozen["documents"][identifier][axis],
                            f"Frozen {side} {metric} inventory differs for {tool}/{identifier}")
    return common


def run(selection, lock, sources, runs, paired, paired_sha256):
    code_paths = {
        "reflowbench.prose_compatibility": Path(prose_compatibility.__file__),
        "scripts.compatibility_replay": Path(__file__),
    }
    code_pins = {name: digest(path.read_bytes()) for name, path in code_paths.items()}
    paths = {"selection": selection, "lock": lock, "paired": paired}
    inputs = {name: path.read_bytes() for name, path in paths.items()}
    pins = {name: digest(data) for name, data in inputs.items()}
    require(pins["paired"] == paired_sha256, "Paired comparison SHA-256 differs")
    frozen, paired = (read_json(inputs[key]) for key in ("lock", "paired"))
    require(paired["version"] == 1 and paired["official"] is False and paired["cohort"] == "rb56",
            "Expected the frozen Round 56 paired comparison")
    require(all(paired["input_sha256"][key] == pins[key] for key in ("selection", "lock")),
            "Paired selection and lock SHA-256 bindings differ")
    require(paired["diagnostic_code_sha256"] == transfer56.DIAGNOSTIC_PINS,
            "Paired diagnostic pins differ")
    transfer56.check_code(transfer56.DIAGNOSTIC_PINS)
    rows, references = transfer56.load_inputs(selection, sources, frozen)
    records = paired["documents"]
    require(records.keys() == references.keys()
            and all(document.keys() == set(reassess.TOOLS) for document in records.values()),
            "Paired tool or document inventory differs")
    common = check_counts(paired, records, rows, frozen)
    binding_rows = [{"id": row["id"], "sha256": {"pdf": row["pdf_sha256"]}} for row in rows]
    ledgers, ledger_pins = {}, {}
    for tool in reassess.TOOLS:
        binding, ledgers[tool] = ledger(runs / tool, tool, binding_rows)
        require(binding["version"] == frozen["converter_versions"][tool],
                f"Converter version differs for {tool}")
        ledger_pins[tool] = binding["ledger_sha256"]

    changes = defaultdict(dict)
    for entry in paired["changes"]:
        if entry["metric"] == "prose":
            group = changes[entry["document_id"], entry["tool"]]
            key = entry["obligation_id"]
            require(key not in group, f"Duplicate paired prose transition for {key}")
            group[key] = (entry["before"], entry["after"], entry["evidence"])

    candidates, replayed = [], []
    for row in rows:
        identifier = row["id"]
        nodes = references[identifier]["prose"]
        has_pair = any("µ" in node["text"] or "μ" in node["text"] for node in nodes)
        pages = []
        if has_pair:
            pdf = (sources / "pdfs" / f"{identifier}.pdf").read_bytes()
            require(digest(pdf) == row["pdf_sha256"], f"PDF changed for {identifier}")
            with pymupdf.open(stream=pdf, filetype="pdf") as document:
                pages = [page.get_text() for page in document]
            replayed.append(identifier)
        for tool in reassess.TOOLS:
            folder = runs / tool
            record = records[identifier][tool]
            bound, _ = artifact(folder, identifier, ledgers[tool][identifier])
            require(bound == record["artifact"] and bound["status"] == record["status"],
                    f"Paired artifact differs for {tool}/{identifier}")
            if not has_pair or bound["status"] not in transfer56.SCORED:
                continue
            epub, _ = bind_output(folder, identifier, bound)
            original = audit_passages(epub, nodes, pages)
            revised = (original if bound["status"] == "empty" else
                       reassess_passages(epub, nodes, pages, baseline=original))
            for side, verdicts in (("before", original), ("after", revised)):
                require(fresh25.distribution(value["audit"] for value in verdicts.values())
                        == record[side]["prose"],
                        f"Frozen {side} prose counts differ for {tool}/{identifier}")
            pairs = reassess.transitions(original, revised, verdict=lambda value: value["audit"])
            transitions = {key: (before, after, revised[key]["evidence"])
                           for key, (before, after) in pairs.items() if before != after}
            require(transitions == changes[identifier, tool],
                    f"Frozen prose transitions differ for {tool}/{identifier}")
            evidence = prose_compatibility.compatibility_candidates(
                epub, nodes, pages, original=original, revised=revised
            )
            bind_output(folder, identifier, bound)
            candidates.extend({"document_id": identifier, "tool": tool, "passage_id": key, **value}
                              for key, value in evidence.items())

    require(all(digest(path.read_bytes()) == pins[name] for name, path in paths.items()),
            "A pinned report changed during replay")
    require(all(digest(path.read_bytes()) == code_pins[name] for name, path in code_paths.items()),
            "Supplementary code changed during replay")
    require(all(digest((runs / tool / "run.jsonl").read_bytes()) == pin
                for tool, pin in ledger_pins.items()), "A ledger changed during replay")
    transfer56.check_code(transfer56.DIAGNOSTIC_PINS)

    def aggregate(ids, bank):
        evidence = [item for item in candidates if item["document_id"] in ids]
        counts = Counter((item["tool"], item["revised"]) for item in evidence)
        return {
            tool: {**bank[tool]["prose"],
                   "same_reading_candidates": {state: counts[tool, state]
                                               for state in ("failed", "unknown")}}
            for tool in reassess.TOOLS
        }

    return {
        "version": 1, "cohort": "rb56", "official": False, "input_sha256": pins,
        "ledger_sha256": ledger_pins,
        "supplement_code_sha256": code_pins,
        "documents": len(rows), "verified_artifacts": sum(len(items) for items in records.values()),
        "prose_replayed": sorted(replayed), "common_documents": len(common),
        "all": aggregate(records, paired["all"]),
        "common": aggregate(set(common), paired["common"]["tools"]),
        "candidates": sorted(candidates, key=lambda item: (item["document_id"], item["tool"],
                                                           item["passage_id"])),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("selection", "lock", "sources", "runs", "paired", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--paired-sha256", required=True)
    args = vars(parser.parse_args(argv))
    output = args.pop("output")
    require(not output.exists(), "Output path must be new")
    write_new(output, run(**args))


if __name__ == "__main__":
    main()
