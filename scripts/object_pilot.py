"""Aggregate reviewed object fidelity for the local paired conversion pilot."""

import argparse
import json
from pathlib import Path
import re

from reflowbench.object_fidelity import aggregate_object_fidelity, score_object_fidelity
from scripts.reviewed_comparison import output


SIDES = ("calibre", "vermicell")


def run(root, pdfs, ids):
    identifiers = ids.read_text().split()
    if (not identifiers or len(set(identifiers)) != len(identifiers)
            or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", identifier)
                   for identifier in identifiers)):
        raise ValueError("Expected unique document identifiers")
    documents = {}
    for identifier in identifiers:
        pdf = pdfs / f"{identifier}.pdf"
        evidence = root / "packs" / identifier / "evidence.json"
        scores = {}
        for side in SIDES:
            try:
                epub, artifact = output(root / side, identifier)
                review = root / "objects" / side / f"{identifier}.json"
                score = score_object_fidelity(pdf, evidence, epub, review)
                if score["epub_sha256"] != artifact.get("epub_sha256"):
                    raise ValueError("EPUB changed during scoring")
                for counts in score["categories"].values():
                    review_counts = counts["reviews"]
                    if review_counts["missing"]:
                        raise ValueError("Missing obligation assessments")
                    expected_refusals = counts["obligations"] if epub is None else 0
                    if review_counts["refused"] != expected_refusals:
                        raise ValueError("Object assessments disagree with conversion refusal status")
            except (OSError, ValueError, KeyError) as exc:
                raise ValueError(f"Document {identifier}, {side}: {exc}") from exc
            scores[side] = {"artifact": artifact, **score}
        documents[identifier] = scores
    paired = [
        scores for scores in documents.values()
        if all(scores[side]["artifact"]["status"] == "returned" for side in SIDES)
    ]
    return {
        "version": 1,
        "documents": documents,
        "all": {
            side: aggregate_object_fidelity(scores[side] for scores in documents.values())
            for side in SIDES
        },
        "paired": {
            side: aggregate_object_fidelity(scores[side] for scores in paired)
            for side in SIDES
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--pdfs", type=Path, required=True)
    parser.add_argument("--ids", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = run(args.root, args.pdfs, args.ids)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
