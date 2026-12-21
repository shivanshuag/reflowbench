"""Score mathematical obligations across five pinned publisher JATS articles."""

import argparse
from collections import Counter
from pathlib import Path
import re

from reflowbench.math_quality import AXES, FORMULA_TAGS, _sha256, compare
from scripts.reviewed_comparison import SIDES, digest, read_json, require, write_new


ORIGINAL = "plos-one-0337884"
TOOLS = dict(zip(SIDES, ("calibre", "vermicell"), strict=True))
OUTCOMES = ("pass", "fail", "unresolved")


def _index(rows, label):
    result = {}
    for row in rows:
        identifier = row["id"]
        require(identifier not in result, f"Duplicate document in {label}")
        result[identifier] = row
    return result


def _role(rows, side):
    return {
        "formulas": len(rows),
        "reviewed_formulas": sum("review" in row[side] for row in rows),
        "representation": dict(Counter(row[side]["representation"] for row in rows)),
        "location": dict(Counter(row[side]["location"] for row in rows)),
        "source_support": dict(Counter(row["source_support"] for row in rows)),
        "axes": {
            axis: dict(zip(OUTCOMES, (sum(row[side]["axes"][axis] is value for row in rows)
                                      for value in (True, False, None)), strict=True))
            for axis in AXES
        },
    }


def _counts(rows, side):
    return {role: _role([row for row in rows if row["role"] == role], side)
            for role in sorted(FORMULA_TAGS)}


def _cohort(args):
    root = args.pilot
    ids = (root / "jats.ids").read_text().split()
    require(len(ids) == len(set(ids)) == 4 and ORIGINAL not in ids
            and all(re.fullmatch(r"plos-one-[0-9]{7}", value) for value in ids),
            "Expected four distinct publisher article IDs")
    manifest_bytes = args.manifest.read_bytes()
    require(digest(manifest_bytes) == args.freeze_sha256, "Frozen manifest SHA-256 differs")
    manifest = read_json(manifest_bytes)
    require(type(manifest["version"]) is int and manifest["version"] == 1, "Invalid frozen manifest")
    records = _index(manifest["documents"], "frozen manifest")
    original = read_json(args.original_pins.read_bytes())
    require(original["document_id"] == ORIGINAL, "Unexpected reviewed document")
    review_hash = original["sha256"]["final_math_reviews"]
    require(_sha256(args.reviews) == review_hash, "Math reviews SHA-256 differs")

    ledgers, versions = {}, {}
    for tool in TOOLS.values():
        data = (root / tool / "run.jsonl").read_bytes()
        ledger = _index((read_json(line) for line in data.splitlines()), tool)
        selected = {identifier: ledger[identifier] for identifier in ids}
        release = {row["tool"]["version"] for row in selected.values()}
        require(len(release) == 1 and all(
            row["tool"]["name"] == tool and row["status"] == "emitted"
            and row["source_sha256"] == records[identifier]["sha256"]["pdf"]
            and re.fullmatch(r"[a-f0-9]{64}", row["output_sha256"] or "")
            for identifier, row in selected.items()
        ), f"Unexpected EPUB ledger records for {tool}")
        ledgers[tool] = selected
        versions[tool] = {"version": release.pop(), "ledger_sha256": digest(data)}

    all_rows, documents = [], []
    for identifier in sorted([*ids, ORIGINAL]):
        is_original = identifier == ORIGINAL
        hashes = original["sha256"] if is_original else {
            "jats": records[identifier]["sha256"]["publisher_jats"],
            "epubs": {side: ledgers[tool][identifier]["output_sha256"] for side, tool in TOOLS.items()},
        }
        jats = root / "publisher" / "xml" / f"{identifier}.xml"
        epubs = [root / tool / f"{identifier}.epub" for tool in TOOLS.values()]
        require(_sha256(jats) == hashes["jats"], f"JATS SHA-256 differs for {identifier}")
        require(all(_sha256(epub) == hashes["epubs"][side]
                    for side, epub in zip(SIDES, epubs, strict=True)),
                f"EPUB SHA-256 differs for {identifier}")
        result = compare(jats, *epubs, reviews=args.reviews if is_original else None, objective=True)
        require(result["jats_sha256"] == hashes["jats"] and result["epub_sha256"] == hashes["epubs"]
                and (not is_original or _sha256(args.reviews) == review_hash),
                f"Input hashes changed while scoring {identifier}")
        rows = result["formulas"]
        all_rows.extend(rows)
        documents.append({
            "id": identifier,
            "jats_sha256": hashes["jats"],
            "formulas": len(rows),
            "tools": {tool: {"epub_sha256": hashes["epubs"][side], "by_role": _counts(rows, side)}
                      for side, tool in TOOLS.items()},
        })
    return {
        "version": 1,
        "method": "objective_display_and_inline_with_pinned_reviews",
        "cohort_size": len(documents),
        "formulas": len(all_rows),
        "frozen_manifest_sha256": args.freeze_sha256,
        "reviewed_document_id": ORIGINAL,
        "math_reviews_sha256": review_hash,
        "reviewed_converter_versions": {tool: original["converters"][side]["version"]
                                        for side, tool in TOOLS.items()},
        "tools": {tool: {**versions[tool], "by_role": _counts(all_rows, side)}
                  for side, tool in TOOLS.items()},
        "documents": documents,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--original-pins", type=Path, default=Path("docs/five-math.json"))
    parser.add_argument("--reviews", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_new(args.out, _cohort(args))
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
