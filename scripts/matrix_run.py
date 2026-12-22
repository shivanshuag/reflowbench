"""Compare selectable text across local tools on a hash-pinned reviewed corpus."""

import argparse
from collections import Counter
from io import BytesIO
from itertools import combinations
from pathlib import Path
import re

from rapidfuzz.distance import Levenshtein

from reflowbench.content_alignment import _occurrences
from reflowbench.content_evidence import evidence_axes
from reflowbench.editorial import load_plan
from reflowbench.epub import _label, read_epub
from scripts.content_run import intersection, inversions, measure, order_ids, rate, rates
from scripts.reviewed_comparison import (
    SCOPE, digest, load_bundle, nonblank, output, read_json, require, write_new,
)

TRACKS = {
    "native_epub": ("calibre", "vermicell"),
    "extraction_only": ("poppler", "pymupdf", "pdfminer", "pypdf", "pdfium", "pdfbox",
                        "pdfjs", "cam-pdf"),
}
STATUSES = ("returned", "empty", "refused", "error", "timeout")


def frozen_records(path, expected):
    data = path.read_bytes()
    require(digest(data) == expected, "Frozen manifest SHA-256 differs")
    manifest = read_json(data)
    require(type(manifest["version"]) is int and manifest["version"] == 1
            and manifest["status"] == SCOPE and manifest["official"] is False,
            "Invalid frozen manifest")
    records = manifest["documents"]
    ids = [row["id"] for row in records]
    require(ids and len(set(ids)) == len(ids)
            and all(re.fullmatch(r"[a-z0-9][a-z0-9-]*", identifier) for identifier in ids),
            "Invalid frozen document IDs")
    return records


def ledger(folder, name, records):
    data = (folder / "run.jsonl").read_bytes()
    rows = {}
    for line in data.splitlines():
        row = read_json(line)
        identifier = row["id"]
        require(identifier not in rows, f"Duplicate ledger ID for {name}/{identifier}")
        rows[identifier] = row
    selected = {}
    versions = set()
    for record in records:
        identifier = record["id"]
        require(identifier in rows, f"Missing ledger row for {name}/{identifier}")
        row = rows[identifier]
        require(row["tool"]["name"] == name and nonblank(row["tool"]["version"]),
                f"Invalid tool identity for {name}/{identifier}")
        require(row["source_sha256"] == record["sha256"]["pdf"],
                f"Ledger PDF hash differs for {name}/{identifier}")
        versions.add(row["tool"]["version"])
        selected[identifier] = row
    require(len(versions) == 1, f"Mixed ledger versions for {name}")
    return {"version": versions.pop(), "ledger_sha256": digest(data)}, selected


def artifact(folder, identifier, row):
    epub = folder / f"{identifier}.epub"
    refusal = folder / f"{identifier}.refusal.json"
    report = folder / f"{identifier}.report.json"
    log = folder / f"{identifier}.log"
    status = row["status"]
    bound = {"status": status}
    if status == "emitted":
        require(not refusal.exists() and not refusal.is_symlink()
                and (not report.exists() or read_json(report.read_bytes()).get("gaveUp") is None),
                f"Conflicting emitted and refusal artifacts for {identifier}")
        data = epub.read_bytes()
        bound["epub_sha256"] = digest(data)
        require(bound["epub_sha256"] == row["output_sha256"],
                f"EPUB SHA-256 differs for {identifier}")
        text = _label(read_epub(BytesIO(data))["text"])
        return {**bound, "status": "returned" if text else "empty"}, text

    require(row["output_sha256"] is None and not epub.exists() and not epub.is_symlink(),
            f"Unexpected output for {status}/{identifier}")
    if status == "refused":
        if "report_sha256" in row or "log_sha256" in row:
            require(all(nonblank(row.get(key)) for key in ("report_sha256", "log_sha256"))
                    and "refusal_sha256" not in row
                    and not refusal.exists() and not refusal.is_symlink(),
                    f"Conflicting or incomplete native refusal binding for {identifier}")
            _, bound = output(folder, identifier)
            require(all(bound[key] == row[key] for key in ("report_sha256", "log_sha256")),
                    f"Refusal artifact SHA-256 differs for {identifier}")
        elif "refusal" in row:
            data = refusal.read_bytes()
            marker = read_json(data)
            require(marker == row["refusal"] and nonblank(marker.get("code"))
                    and nonblank(marker.get("reason")) and not report.exists(),
                    f"Refusal marker disagrees with ledger for {identifier}")
            bound["refusal_sha256"] = digest(data)
            require(row.get("refusal_sha256", bound["refusal_sha256"]) == bound["refusal_sha256"],
                    f"Refusal marker SHA-256 differs for {identifier}")
        else:
            raise ValueError(f"Missing refusal binding for {identifier}")
    else:
        require(status in {"error", "timeout"} and nonblank(row.get("error"))
                and not any(path.exists() or path.is_symlink() for path in (refusal, report)),
                f"Invalid failure entry for {identifier}")
        if log.exists():
            bound["log_sha256"] = digest(log.read_bytes())
        if "log_sha256" in row:
            require(row["log_sha256"] == bound.get("log_sha256"),
                    f"Failure log SHA-256 differs for {identifier}")
    return bound, ""


def extra_exact_metrics(units, retained, excluded, text, alignment):
    """Count excess exact spans while reserving retained material."""
    matches = {match["id"]: (match["start"], match["end"])
               for match in alignment["matches"]}
    used = {offset for start, end in matches.values() for offset in range(start, end)}
    by_phrase = {}
    for unit in units:
        if unit["id"] in matches:
            by_phrase.setdefault(unit["text"], set()).add(matches[unit["id"]])
    required = " ".join(retained)
    selectable = {unit["text"] for unit in units}
    duplicate = set()
    leaks = set()
    # Longer matching retained spans protect embedded exclusion phrases.
    for phrase in sorted(set(retained) | excluded, key=lambda value: (-len(value), value)):
        allowance = sum(1 for _ in _occurrences(phrase, required))
        spans = list(_occurrences(phrase, text))
        anchors = by_phrase.get(phrase, set())
        spans.sort(key=lambda span: (
            span not in anchors,
            not all(offset in used for offset in range(*span)),
            span,
        ))
        for start, end in spans[:allowance]:
            used.update(range(start, end))
        for span in spans[allowance:]:
            if phrase in selectable:
                duplicate.add(span)
            if phrase in excluded:
                leaks.add(span)

    def unprotected(spans):
        return {span for span in spans if used.isdisjoint(range(*span))}

    def characters(spans):
        return len({offset for start, end in spans for offset in range(start, end)})

    duplicate = unprotected(duplicate)
    duplicate_offsets = {offset for start, end in duplicate for offset in range(start, end)}
    leaks = {span for span in unprotected(leaks) if duplicate_offsets.isdisjoint(range(*span))}
    return {
        "exact_duplicate_output_chars": len(duplicate_offsets),
        "exact_exclusion_output_chars": characters(leaks),
        "exact_exclusion_occurrences": len(leaks),
    }


def track_intersection(units, names, alignments):
    matches = {
        name: {match["id"]: match for match in alignments[name]["alignment"]["matches"]}
        for name in names
    }
    shared = [unit for unit in units if all(unit["id"] in matches[name] for name in names)]
    identifiable = order_ids(units)
    ordered = [unit["id"] for unit in shared if unit["id"] in identifiable]
    counts = {"units": len(shared), "chars": sum(len(unit["text"]) for unit in shared),
              "anchored_pairs": len(ordered) * (len(ordered) - 1) // 2}
    for name in names:
        counts[name] = {
            "edits": sum(matches[name][unit["id"]]["edits"] for unit in shared),
            "inversions": inversions(matches[name][identifier]["start"] for identifier in ordered),
        }
    return counts


def aggregate_intersections(names, intersections):
    counts = {field: sum(item[field] for item in intersections)
              for field in ("units", "chars", "anchored_pairs")}
    for name in names:
        edits = sum(item[name]["edits"] for item in intersections)
        reversed_pairs = sum(item[name]["inversions"] for item in intersections)
        counts[name] = {"edits": edits, "cer": rate(edits, counts["chars"]),
                        "inversions": reversed_pairs,
                        "inversion_fraction": rate(reversed_pairs, counts["anchored_pairs"])}
    return counts


def editorial_ordered(target, text):
    reference = " ".join(target.split())
    actual = " ".join(text.split())
    return {"edits": Levenshtein.distance(reference, actual), "ref_chars": len(reference),
            "bounded": False}


def reviewed_document(args, record):
    identifier = record["id"]
    actual, data, plan = load_bundle(args, identifier)
    require(actual == record, f"Frozen source bundle differs for {identifier}")
    _, elements, order = load_plan(data["reference"], plan, data["pdf"])
    evidence = read_json(data["evidence"])
    routed = set(evidence_axes(evidence, None)["excluded_ids"])
    return data, elements, order, routed


def measure_document(args, record, ledgers, *, tracks=TRACKS, reviewed=None):
    identifier = record["id"]
    _, elements, order, routed = reviewed_document(args, record) if reviewed is None else reviewed
    units = [{"id": key, "text": elements[key]["phrase"]} for key in order if key not in routed]
    retained = [elements[key]["phrase"] for key in order]
    excluded = {row["phrase"] for row in elements.values() if row["disposition"] == "exclude"}
    target = " ".join(retained)
    measured, alignments = {}, {}
    for name, entries in ledgers.items():
        binding, text = artifact(args.runs / name, identifier, entries[identifier])
        counts, details = measure(units, text, binding["status"] == "refused")
        counts.update(extra_exact_metrics(units, retained, excluded, text, details["alignment"]))
        counts["failed_units"] = len(units) if binding["status"] in {"error", "timeout"} else 0
        counts["unresolved_units"] -= counts["failed_units"]
        ordered = editorial_ordered(target, text)
        measured[name] = {"artifact": binding, "selectable": counts,
                          "editorial_ordered": {key: ordered[key]
                                                for key in ("edits", "ref_chars", "bounded")}}
        alignments[name] = details
    pairs, common_units = {}, {}
    for track, names in tracks.items():
        common_units[track] = track_intersection(units, names, alignments)
        for left, right in combinations(names, 2):
            common = intersection(units, {"baseline": alignments[left], "candidate": alignments[right]})
            common[left] = common.pop("baseline")
            common[right] = common.pop("candidate")
            pairs[f"{left}/{right}"] = common
    return {"id": identifier, "source_sha256": record["sha256"],
            "routed_text_units": len(routed.intersection(order)), "tools": measured,
            "common_units": common_units, "pairs": pairs}


def summarize_tool(items):
    totals = Counter()
    for item in items:
        totals.update({key: value for key, value in item["selectable"].items() if type(value) is int})
    ordered = {key: sum(item["editorial_ordered"][key] for item in items)
               for key in ("edits", "ref_chars", "bounded")}
    ordered["bounded_documents"] = ordered.pop("bounded")
    ordered["cer"] = rate(ordered["edits"], ordered["ref_chars"])
    statuses = Counter(item["artifact"]["status"] for item in items)
    return {"documents": len(items), "statuses": {key: statuses[key] for key in STATUSES},
            "selectable": {**totals, **rates(Counter(totals))}, "editorial_ordered": ordered}


def summarize_track(track, names, rows):
    def returned(row, name):
        return row["tools"][name]["artifact"]["status"] in {"returned", "empty"}

    common = [row for row in rows if all(returned(row, name) for name in names)]
    tools = {name: {
        "all": summarize_tool([row["tools"][name] for row in rows]),
        "returned": summarize_tool([row["tools"][name] for row in rows if returned(row, name)]),
        "common_returned": summarize_tool([row["tools"][name] for row in common]),
    } for name in names}
    pairs = {}
    for left, right in combinations(names, 2):
        key = f"{left}/{right}"
        paired = [row for row in rows if returned(row, left) and returned(row, right)]
        intersections = [row["pairs"][key] for row in paired]
        counts = aggregate_intersections((left, right), intersections)
        pairs[key] = {"common_returned_documents": len(paired), **counts}
    shared = aggregate_intersections(names, [row["common_units"][track] for row in common])
    return {"common_returned_documents": len(common), "common_units": shared, "tools": tools,
            "pairs": pairs}


def run(args):
    records = frozen_records(args.manifest, args.freeze_sha256)
    metadata, ledgers = {}, {}
    for names in TRACKS.values():
        for name in names:
            metadata[name], ledgers[name] = ledger(args.runs / name, name, records)
    rows = [measure_document(args, record, ledgers) for record in records]
    write_new(args.out, {
        "version": 1, "official": False, "freeze_sha256": args.freeze_sha256,
        "document_count": len(rows), "tools": metadata, "documents": rows,
        "tracks": {track: summarize_track(track, names, rows) for track, names in TRACKS.items()},
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("manifest", "runs", "packs", "pdfs", "out"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--publisher", type=Path)
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--specification", type=Path, default=Path("docs/ideal-epub.md"))
    try:
        run(parser.parse_args())
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        parser.exit(1, f"Matrix comparison failed: {error}\n")


if __name__ == "__main__":
    main()
