"""Compare equal-document and pooled passage weights on common and all attempts."""

import argparse
from fractions import Fraction
from pathlib import Path

from scripts.fresh25 import STATES
from scripts.matrix_run import STATUSES
from scripts.reassess import METRICS
from scripts.reviewed_comparison import digest, read_json, require, strings, write_new
from scripts.transfer56 import SCORED


UNAVAILABLE_STATUSES = tuple(status for status in STATUSES if status not in SCORED)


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


def summarize(tool_rows, eligible, *, include_unavailable=False):
    n = len(eligible)
    expected = sum(eligible)
    tools = {}
    for tool, rows in tool_rows.items():
        totals = {state: sum(row[state] for row in rows) for state in STATES}
        details = {}
        if include_unavailable:
            by_status = {status: 0 for status in UNAVAILABLE_STATUSES}
            for row in rows:
                if "unavailable_status" in row:
                    by_status[row["unavailable_status"]] += row["expected"]
            totals["unavailable"] = sum(by_status.values())
            details["unavailable_by_status"] = by_status
        tools[tool] = {
            "counts": totals,
            "equal_document_pass_rate": (
                float(sum(Fraction(row["passed"], row["expected"]) for row in rows) / n)
                if n else None
            ),
            "pooled_pass_rate": totals["passed"] / expected if expected else None,
            **details,
        }
    return {"n": n, "eligible_passages": expected, "tools": tools}


def metric_scores(metric, expected, record, archived, label):
    status = record["status"]
    scored = status in SCORED
    if metric != "flow":
        evaluated = expected if scored else 0
        before = checked_counts(record["before"][metric], evaluated, f"{label}/before")
        after = checked_counts(record["after"][metric], evaluated, f"{label}/after")
        unavailable = record["unavailable"][metric]
        require(type(unavailable) is int and unavailable == expected - evaluated,
                f"Unexpected unavailable passages for {label}")
    if not scored:
        require(not archived.get("scores"), f"Unexpected strict scores for {label}")
        counts = {"expected": expected, **dict.fromkeys(STATES, 0), "unavailable_status": status}
        return {"strict": counts} if metric == "flow" else {"before": counts, "after": counts}
    strict = checked_counts(archived["scores"][metric], expected, label)
    if metric == "flow":
        return {"strict": strict}
    require(before == strict, f"Paired baseline differs from strict archive for {label}")
    return {"before": before, "after": after}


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

    axes, all_axes = {}, {}
    common_ids = set(common)
    for metric in (*METRICS, "flow"):
        stages = ("strict",) if metric == "flow" else ("before", "after")
        common_rows = {stage: {tool: [] for tool in tools} for stage in stages}
        all_rows = {stage: {tool: [] for tool in tools} for stage in stages}
        common_eligible, all_eligible = [], []
        for identifier, document in archived.items():
            reference_axis = "inline_math" if metric.startswith("inline_math_") else "prose"
            expected = document["reference"][reference_axis]
            require(type(expected) is int and expected >= 0,
                    f"Invalid reference denominator for {identifier}/{metric}")
            shared = identifier in common_ids
            if expected:
                all_eligible.append(expected)
                if shared:
                    common_eligible.append(expected)
            for tool in tools:
                label = f"{identifier}/{tool}/{metric}"
                scores = metric_scores(metric, expected, rows[identifier][tool], document["tools"][tool], label)
                if expected:
                    for stage, counts in scores.items():
                        all_rows[stage][tool].append(counts)
                        if shared:
                            common_rows[stage][tool].append(counts)
        axes[metric] = {stage: summarize(common_rows[stage], common_eligible) for stage in stages}
        all_axes[metric] = {
            stage: summarize(all_rows[stage], all_eligible, include_unavailable=True) for stage in stages
        }
    return {
        "version": 1, "cohort": paired["cohort"], "official": False, "input_sha256": pins,
        "common": {"ids": common, "n": len(common)}, "axes": axes,
        "all_attempts": {"ids": list(archived), "n": len(archived), "axes": all_axes},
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
