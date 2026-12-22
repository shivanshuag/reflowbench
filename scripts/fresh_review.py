"""Join independent fresh25 labels with the private sampling key."""

import argparse
from pathlib import Path
import re

from scripts.reviewed_comparison import nonblank, read_json, require, write_new


TOOLS = ("calibre", "vermicell", "pymupdf")
AXES = ("prose", "inline_math")
VERDICTS = ("passed", "failed", "unknown")
STATUSES = ("preserved", "damaged", "unclear")
IDENTITY = ("axis", "document_id", "obligation_id")
LABEL_FIELDS = {"status", "page", "reason", "paragraph_split"}
IDENTIFIER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PRIVATE_PATH = re.compile(r"(?:^|[\s`(\"'])(?:/\S|[A-Za-z]:[\\/]|file://)")


def cases(path):
    payload = read_json(path.read_bytes())
    require(isinstance(payload, dict) and payload.keys() == {"cases"}
            and isinstance(payload["cases"], dict), "Expected a keyed review case file")
    return payload["cases"]


def read_labels(paths):
    result = {}
    for path in paths:
        labels = read_json(path.read_bytes())
        require(isinstance(labels, dict), "Expected a keyed label object")
        require(not result.keys() & labels.keys(), "Duplicate review label across files")
        result.update(labels)
    return result


def rate(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "rate": numerator / denominator if denominator else None}


def summarize(rows):
    table = {verdict: dict.fromkeys(STATUSES, 0) for verdict in VERDICTS}
    for row in rows:
        table[row["verdict"]][row["status"]] += 1
    passed, failed, unknown = (table[verdict] for verdict in VERDICTS)
    return {
        "reviewed": len(rows),
        "verdicts_by_review_status": table,
        "machine_abstentions": {"total": sum(unknown.values()), "review_statuses": unknown},
        "false_alarm_among_machine_failures": rate(failed["preserved"],
                                                   failed["preserved"] + failed["damaged"]),
        "miss_among_machine_passes": rate(passed["damaged"], passed["preserved"] + passed["damaged"]),
        "false_positive_rate": rate(failed["preserved"], passed["preserved"] + failed["preserved"]),
        "false_negative_rate": rate(passed["damaged"], passed["damaged"] + failed["damaged"]),
    }


def review_report(index, key, labels):
    require(index.keys() == key.keys(), "Blind index and private key identify different cases")
    require(labels.keys() == index.keys(), "Review labels must cover every drawn case exactly once")
    private_aliases = set(index)
    seen_cells = set()
    rows = []
    for alias, selection in key.items():
        blind, label = index[alias], labels[alias]
        require(isinstance(blind, dict) and isinstance(selection, dict),
                "Invalid blind index or private key row")
        require(all(nonblank(selection.get(field)) and selection[field] == blind.get(field)
                    for field in IDENTITY), "Review identities differ from the private key")
        axis, document, obligation = (selection[field] for field in IDENTITY)
        tool, verdict = selection.get("tool"), selection.get("verdict")
        require(axis in AXES and tool in TOOLS and verdict in VERDICTS
                and IDENTIFIER.fullmatch(document) and IDENTIFIER.fullmatch(obligation)
                and type(selection.get("population")) is int and selection["population"] > 0,
                "Invalid sampled case")
        cell = (tool, axis, verdict)
        require(cell not in seen_cells, "Multiple sampled cases in one review cell")
        seen_cells.add(cell)
        require(isinstance(label, dict) and label.keys() == LABEL_FIELDS, "Invalid review label fields")
        page, split, reason = label["page"], label["paragraph_split"], label["reason"]
        require(label["status"] in STATUSES and (page is None or (type(page) is int and page > 0))
                and (split is None or type(split) is bool) and nonblank(reason), "Invalid review label")
        require(not any(code in reason for code in private_aliases) and not PRIVATE_PATH.search(reason),
                "Review reasons must omit private aliases and file paths")
        rows.append({"axis": axis, "document_id": document, "obligation_id": obligation,
                     "tool": tool, "verdict": verdict, **label})
    rows.sort(key=lambda row: (row["tool"], row["axis"], row["verdict"]))
    return {
        "version": 1,
        "official": False,
        "scope": "Unweighted stratified spot checks on the prospective 25-document cohort",
        "aggregate": summarize(rows),
        "by_tool": {tool: summarize([row for row in rows if row["tool"] == tool]) for tool in TOOLS},
        "by_axis": {axis: summarize([row for row in rows if row["axis"] == axis]) for axis in AXES},
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--labels", required=True, nargs="+", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    write_new(args.out, review_report(cases(args.index), cases(args.key), read_labels(args.labels)))


if __name__ == "__main__":
    main()
