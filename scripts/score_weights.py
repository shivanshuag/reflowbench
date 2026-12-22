"""Compare equal-document and pooled passage weights on common scored EPUBs."""

import argparse
from fractions import Fraction
from pathlib import Path

from scripts.fresh25 import STATES
from scripts.matrix_run import STATUSES
from scripts.reassess import METRICS
from scripts.reviewed_comparison import digest, read_json, require, strings, write_new
from scripts.transfer56 import SCORED


def checked_counts(counts, expected, label):
    fields = ("expected", *STATES)
    require(isinstance(counts, dict) and all(field in counts for field in fields),
            f"Missing counts for {label}")
    values = {field: counts[field] for field in fields}
    require(all(type(value) is int and value >= 0 for value in values.values())
            and values["expected"] == expected
            and sum(values[state] for state in STATES) == expected,
            f"Invalid denominator or verdict counts for {label}")
    return values


def summarize(tool_rows, eligible):
    n = len(eligible)
    expected = sum(eligible)
    tools = {}
    for tool, rows in tool_rows.items():
        totals = {state: sum(row[state] for row in rows) for state in STATES}
        tools[tool] = {
            "counts": totals,
            "equal_document_pass_rate": (
                float(sum(Fraction(row["passed"], row["expected"]) for row in rows) / n)
                if n else None
            ),
            "pooled_pass_rate": totals["passed"] / expected if expected else None,
        }
    return {"n": n, "eligible_passages": expected, "tools": tools}


def compare(paired, archive, pins):
    require(all(type(report.get("version")) is int and report["version"] == 1
                for report in (paired, archive)), "Unsupported report version")
    require(all(paired["input_sha256"].get(key) == value for key, value in {
        "archive": pins["archive"],
        "lock": archive["reference_lock_sha256"],
        "selection": archive["selection_sha256"],
    }.items()), "Report SHA-256 bindings differ")
    rows = paired["documents"]
    archived = {row["id"]: row for row in archive["documents"]}
    require(len(archived) == len(archive["documents"]) and rows.keys() == archived.keys(),
            "Document inventories differ")
    tools = sorted(archive["tools"])
    require(tools and all(document.keys() == archive["tools"].keys() for document in rows.values())
            and all(document["tools"].keys() == archive["tools"].keys() for document in archived.values()),
            "Tool inventories differ")

    common = []
    for identifier, document in archived.items():
        statuses = []
        for tool in tools:
            record = rows[identifier][tool]
            artifact = document["tools"][tool]["artifact"]
            status = artifact["status"]
            require(status in STATUSES and record["status"] == status and record["artifact"] == artifact,
                    f"Artifact binding differs for {identifier}/{tool}")
            statuses.append(status)
        if all(status in SCORED for status in statuses):
            common.append(identifier)
    for ids in (paired["common"]["ids"], archive["common_scored"]["ids"]):
        require(strings(ids) and len(ids) == len(common) and set(ids) == set(common),
                "Common scored document inventories differ")

    axes = {}
    for metric in (*METRICS, "flow"):
        stages = ("strict",) if metric == "flow" else ("before", "after")
        metric_rows = {stage: {tool: [] for tool in tools} for stage in stages}
        eligible = []
        for identifier in common:
            document = archived[identifier]
            reference_axis = "inline_math" if metric.startswith("inline_math_") else "prose"
            expected = document["reference"][reference_axis]
            require(type(expected) is int and expected >= 0,
                    f"Invalid reference denominator for {identifier}/{metric}")
            if expected:
                eligible.append(expected)
            for tool in tools:
                label = f"{identifier}/{tool}/{metric}"
                strict = checked_counts(document["tools"][tool]["scores"][metric], expected, label)
                if metric == "flow":
                    if expected:
                        metric_rows["strict"][tool].append(strict)
                    continue
                record = rows[identifier][tool]
                before = checked_counts(record["before"][metric], expected, f"{label}/before")
                after = checked_counts(record["after"][metric], expected, f"{label}/after")
                require(before == strict, f"Paired baseline differs from strict archive for {label}")
                unavailable = record["unavailable"][metric]
                require(type(unavailable) is int and unavailable == 0,
                        f"Unexpected unavailable passages for {label}")
                if expected:
                    metric_rows["before"][tool].append(before)
                    metric_rows["after"][tool].append(after)
        axes[metric] = {stage: summarize(metric_rows[stage], eligible) for stage in stages}
    return {
        "version": 1, "cohort": paired["cohort"], "official": False, "input_sha256": pins,
        "common": {"ids": common, "n": len(common)}, "axes": axes,
    }


def run(paired, archive):
    inputs = {"paired": paired.read_bytes(), "archive": archive.read_bytes()}
    pins = {name: digest(data) for name, data in inputs.items()}
    return compare(read_json(inputs["paired"]), read_json(inputs["archive"]), pins)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paired", type=Path, required=True, help="Paired diagnostic report")
    parser.add_argument("--archive", type=Path, required=True, help="Strict archive used by the paired report")
    parser.add_argument("--output", type=Path, required=True, help="New output JSON path")
    args = parser.parse_args(argv)
    require(not args.output.exists(), "Output path must be new")
    write_new(args.output, run(args.paired, args.archive))


if __name__ == "__main__":
    main()
