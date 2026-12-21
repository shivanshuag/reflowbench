"""Compare content alignment on the pinned editorial pilot."""

import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path

from reflowbench.content_alignment import _occurrences, align
from reflowbench.content_evidence import evidence_axes
from reflowbench.epub import _label
from reflowbench.math_quality import AXES, compare

from scripts.reviewed_comparison import (
    SIDES, compare_bundle, digest, frozen_inputs, pack_paths, read_json, require,
    summary, write_new,
)


def verified_math(args, record, tools, pin):
    hashes = pin["sha256"]
    require(record["sha256"]["pdf"] == hashes["reference_pdf"]
            and record["sha256"]["publisher_jats"] == hashes["jats"]
            and dict(zip(SIDES, (artifact["epub_sha256"] for _, artifact in tools),
                         strict=True)) == hashes["epubs"]
            and digest(args.math_reviews.read_bytes()) == hashes["final_math_reviews"],
            "Math diagnostic inputs differ from the pin")
    jats = pack_paths(args, record["id"])["publisher_jats"]
    result = compare(jats, *(path for path, _ in tools), reviews=args.math_reviews)
    require(result["jats_sha256"] == hashes["jats"] and result["epub_sha256"] == hashes["epubs"],
            "Math diagnostic hashes changed during comparison")
    for key in ("all_formulas_by_role", "paired_reviewed_subset_by_role"):
        expected = pin[key]
        for role, counts in expected.items():
            formulas = [row for row in result["formulas"] if row["role"] == role]
            if key == "paired_reviewed_subset_by_role" and role == "inline-formula":
                formulas = [row for row in formulas
                            if row["ordinal"] in pin["selection"]["inline_ordinals"]]
            require(len(formulas) == counts["formulas"], f"Math formula inventory differs for {role}")
            for side in SIDES:
                for axis in AXES:
                    statuses = Counter({status: 0 for status in ("pass", "fail", "unresolved")})
                    for row in formulas:
                        value = row[side]["axes"][axis]
                        statuses[{None: "unresolved", True: "pass", False: "fail"}[value]] += 1
                    require(dict(statuses) == counts[side][axis],
                            f"Math counts differ for {key}/{role}/{side}/{axis}")
    return result


def rate(numerator, denominator):
    return numerator / denominator if denominator else None


def inventory(target, output):
    required = Counter(target.split())
    actual = Counter(output.split())
    return {
        "required_tokens": required.total(),
        "output_tokens": actual.total(),
        "shared_tokens": (required & actual).total(),
    }


def inversions(starts):
    return sum(left > right for left, right in combinations(starts, 2))


def order_ids(units):
    keys = {unit["id"]: "".join(unit["text"].split()) for unit in units}
    counts = Counter(keys.values())
    return {identifier for identifier, key in keys.items() if counts[key] == 1}


def measure(units, output, refused):
    alignment = align(units, output)
    by_id = {unit["id"]: unit["text"] for unit in units}
    matches = {match["id"]: match for match in alignment["matches"]}
    identifiable = order_ids(units)
    anchored = [matches[identifier]["start"] for identifier in by_id
                if identifier in matches and identifier in identifiable]
    extra = alignment["extras"]
    # A repeated exact unit can remain ambiguous to the aligner. Report excess
    # occurrences independently of assignment, using whole-span boundaries.
    reference = " ".join(by_id.values())
    duplicate = set()
    for phrase in set(by_id.values()):
        count = sum(1 for _ in _occurrences(phrase, reference))
        for start, end in list(_occurrences(phrase, output))[count:]:
            duplicate.update(range(start, end))
    totals = {
        "reference_units": len(units),
        "reference_chars": sum(map(len, by_id.values())),
        "matched_units": len(matches),
        "matched_chars": sum(len(by_id[identifier]) for identifier in matches),
        "matched_edits": sum(match["edits"] for match in matches.values()),
        "unresolved_units": len(alignment["unresolved"]) if not refused else 0,
        "refused_units": len(units) if refused else 0,
        "output_chars": len(output),
        "unassigned_output_chars": sum(end - start for start, end in extra),
        "exact_duplicate_output_chars": len(duplicate),
        "anchored_pairs": len(anchored) * (len(anchored) - 1) // 2,
        "inversions": inversions(anchored),
    }
    totals.update(rates(totals))
    refused_ids = alignment["unresolved"] if refused else []
    if refused:
        alignment["unresolved"] = []
    return totals, {
        "output": output, "alignment": alignment, "refused": refused, "refused_ids": refused_ids,
    }


def rates(counts):
    return {
        "matched_cer": rate(counts["matched_edits"], counts["matched_chars"]),
        "unit_coverage": rate(counts["matched_units"], counts["reference_units"]),
        "character_coverage": rate(counts["matched_chars"], counts["reference_chars"]),
        "unassigned_output_fraction": rate(counts["unassigned_output_chars"], counts["output_chars"]),
        "inversion_fraction": rate(counts["inversions"], counts["anchored_pairs"]),
    }


def intersection(units, results):
    matches = {side: {m["id"]: m for m in results[side]["alignment"]["matches"]} for side in SIDES}
    common = [u for u in units if all(u["id"] in matches[side] for side in SIDES)]
    chars = sum(len(u["text"]) for u in common)
    identifiable = order_ids(units)
    ordered = [unit for unit in common if unit["id"] in identifiable]
    pairs = len(ordered) * (len(ordered) - 1) // 2
    result = {"units": len(common), "chars": chars, "anchored_pairs": pairs}
    for side in SIDES:
        spans = [matches[side][unit["id"]] for unit in common]
        edits = sum(span["edits"] for span in spans)
        reversed_pairs = inversions(matches[side][unit["id"]]["start"] for unit in ordered)
        result[side] = {
            "edits": edits, "cer": rate(edits, chars),
            "inversions": reversed_pairs, "inversion_fraction": rate(reversed_pairs, pairs),
        }
    return result


def aggregate(rows, legacy):
    result = {}
    for name, entries in (("all", rows), ("paired", [
        row for row in rows if all(row[side]["artifact"]["status"] == "returned" for side in SIDES)
    ])):
        chars = sum(row["intersection"]["chars"] for row in entries)
        pairs = sum(row["intersection"]["anchored_pairs"] for row in entries)
        common = {"chars": chars, "units": sum(row["intersection"]["units"] for row in entries),
                  "anchored_pairs": pairs}
        entry = {"documents": len(entries), "intersection": common, "legacy": legacy[name]}
        for side in SIDES:
            edits = sum(row["intersection"][side]["edits"] for row in entries)
            reversed_pairs = sum(row["intersection"][side]["inversions"] for row in entries)
            common[side] = {
                "edits": edits, "cer": rate(edits, chars),
                "inversions": reversed_pairs, "inversion_fraction": rate(reversed_pairs, pairs),
            }
            totals = Counter()
            tokens = Counter()
            for row in entries:
                tokens.update(row[side]["token_inventory"])
                totals.update({key: value for key, value in row[side]["text"].items()
                               if type(value) is int})
            semantics = {}
            for name_axis in ("math", "tables", "visual"):
                axes = [row[side][name_axis] for row in entries]
                counts = {}
                for item in axes:
                    for key, values in item["axes"].items():
                        counts.setdefault(key, Counter()).update(values)
                semantics[name_axis] = {
                    "obligations": sum(item["obligations"] for item in axes),
                    "axes": counts,
                }
            representation = Counter()
            for row in entries:
                representation.update(row[side]["math"].get("representation", {}))
            semantics["math"]["representation"] = representation
            entry[side] = {"text": {**totals, **rates(totals)},
                           "token_inventory": tokens, **semantics}
        result[name] = entry
    return result


def run(args):
    legacy = read_json(args.pilot.read_bytes())
    pin = read_json(args.math_pin.read_bytes())
    args.freeze_sha256 = legacy["freeze_sha256"]
    bundles, outputs = frozen_inputs(args)
    require(len(bundles) == len(legacy["documents"]) == legacy["bins"]["all"]["documents"],
            "Frozen pilot document count differs from legacy pin")
    require(legacy["tools"] == {side: f"{tool['tool']} {tool['version']}"
                                for side, tool in pin["converters"].items()},
            "Converter versions differ between pins")
    require(pin["document_id"] in {record["id"] for record, _, _ in bundles},
            "Pinned math document is absent")
    rows, legacy_rows, details = [], [], {}
    for (record, data, plan), tools, legacy_row in zip(bundles, outputs, legacy["documents"], strict=True):
        require(record["id"] == legacy_row["id"], "Pilot document IDs differ")
        for side, (_, artifact) in zip(SIDES, tools, strict=True):
            require(all(legacy_row[side].get(key) == value for key, value in artifact.items()),
                    f"Pilot artifact differs for {record['id']}/{side}")
        measured_legacy, editorial = compare_bundle(record, data, plan, tools)
        require(measured_legacy == legacy_row, f"Legacy comparison changed for {record['id']}")
        legacy_rows.append(measured_legacy)
        math = verified_math(args, record, tools, pin) if record["id"] == pin["document_id"] else None
        evidence = read_json(data["evidence"])
        semantic = {side: evidence_axes(evidence, path, math, side)
                    for side, (path, _) in zip(SIDES, tools, strict=True)}
        excluded = semantic["baseline"]["excluded_ids"]
        require(excluded == semantic["candidate"]["excluded_ids"], "Text target differs by side")
        units = [{"id": key, "text": _label(editorial["elements"][key]["source_text"])}
                 for key in editorial["target_order"] if key not in excluded]
        row = {"id": record["id"], "source_sha256": record["sha256"],
               "excluded_text_units": len(set(excluded) & set(editorial["target_order"]))}
        sides = {}
        for side, (_, artifact) in zip(SIDES, tools, strict=True):
            counts, sides[side] = measure(units, editorial[side]["normalized_text"],
                                          artifact["status"] == "refused")
            row[side] = {
                "artifact": artifact,
                "text": counts,
                "token_inventory": inventory(editorial["target"], editorial[side]["normalized_text"]),
                **{key: semantic[side][key] for key in ("math", "tables", "visual")},
                "legacy": legacy_row[side],
            }
        row["intersection"] = intersection(units, sides)
        rows.append(row)
        details[record["id"]] = {"summary": row, "units": units, "sides": sides, "math": math}
    require(summary(legacy_rows) == legacy["bins"], "Legacy aggregate changed")
    report = {
        "version": 1, "official": False, "status": legacy["status"],
        "freeze_sha256": args.freeze_sha256, "tools": legacy["tools"],
        "legacy_pin_sha256": digest(args.pilot.read_bytes()),
        "math_pin_sha256": digest(args.math_pin.read_bytes()),
        "bins": aggregate(rows, legacy["bins"]), "documents": rows,
    }
    if args.public:
        require(not args.public.exists(), "Choose a new public report path")
    args.out.mkdir(parents=True, exist_ok=False)
    for identifier, detail in details.items():
        folder = args.out / identifier
        folder.mkdir()
        write_new(folder / "alignment.json", detail)
    write_new(args.out / "summary.json", report)
    if args.public:
        write_new(args.public, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("packs", "pdfs", "publisher", "manifest", "math-reviews", "baseline", "candidate", "out"):
        parser.add_argument(f"--{option}", required=True, type=Path)
    parser.add_argument("--public", type=Path)
    parser.add_argument("--pilot", type=Path, default=Path("docs/five-pilot.json"))
    parser.add_argument("--math-pin", type=Path, default=Path("docs/five-math.json"))
    parser.add_argument("--specification", type=Path, default=Path("docs/ideal-epub.md"))
    try:
        run(parser.parse_args())
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        parser.exit(1, f"Content comparison failed: {exc}\n")


if __name__ == "__main__":
    main()
