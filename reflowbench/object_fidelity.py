"""Summarize hash-pinned reviews of frozen visual obligations."""

import argparse
import hashlib
import json
from pathlib import Path


DIMENSIONS = {
    "table": (
        "coverage", "visual_legibility", "cell_content", "relationships",
        "native_markup", "accessibility",
    ),
    "figure": ("coverage", "visual_fidelity", "association", "accessible_equivalent"),
    "other": ("coverage", "visual_fidelity"),
}
VISUAL_DIMENSIONS = {"visual_legibility", "visual_fidelity"}
REVIEW_TYPES = ("human", "model")


def _sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _read_json(path):
    data = Path(path).read_bytes()
    value = json.loads(data, object_pairs_hook=_unique_object)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value, hashlib.sha256(data).hexdigest()


def _category(obligation):
    if not isinstance(obligation, dict):
        raise ValueError("Every visual obligation must be an object")
    kind = obligation.get("kind")
    if kind in ("table", "table-wrap"):
        return "table"
    if kind in ("figure", "fig"):
        return "figure"
    return "other"


def _reviews(review, pins, categories):
    if review is None:
        return {}, None, None
    data, review_hash = _read_json(review)
    for name, digest in pins.items():
        if name not in data or data[name] != digest:
            raise ValueError(f"Review pin mismatch: {name}")
    reviewer = data.get("reviewer_type")
    if reviewer not in REVIEW_TYPES or not isinstance(data.get("assessments"), list):
        raise ValueError("Expected reviewer_type and an assessments list")

    rows = {}
    for row in data["assessments"]:
        if not isinstance(row, dict):
            raise ValueError("Expected an assessment object")
        index = row.get("obligation_index")
        if type(index) is not int or not 0 <= index < len(categories):
            raise ValueError("Invalid obligation_index")
        if index in rows:
            raise ValueError(f"Duplicate assessment for obligation {index}")
        dimensions = DIMENSIONS[categories[index]]
        fields = {"obligation_index", "status", "evidence", "rendered_review"}
        if row.keys() - fields - set(dimensions):
            raise ValueError(f"Unexpected assessment fields for obligation {index}")
        status = row.get("status")
        locator = row.get("evidence")
        rendered = row.get("rendered_review", False)
        if (status not in ("reviewed", "refused") or type(rendered) is not bool
                or not isinstance(locator, str) or not locator.strip()):
            raise ValueError(f"Invalid assessment metadata for obligation {index}")
        for dimension in dimensions:
            value = row.get(dimension)
            if type(value) is not bool and value is not None and value != "not_applicable":
                raise ValueError(f"Invalid {dimension} for obligation {index}")
            if status == "refused" and value is not None:
                raise ValueError(f"Refused assessment has a rating for obligation {index}")
            if dimension in VISUAL_DIMENSIONS and type(value) is bool and not rendered:
                raise ValueError(f"{dimension} requires rendered review for obligation {index}")
        rows[index] = row
    return rows, reviewer, review_hash


def _counts():
    return {
        category: {
            "obligations": 0,
            "reviews": dict.fromkeys((*REVIEW_TYPES, "refused", "missing"), 0),
            "review_modes": {"rendered": 0, "non_rendered": 0},
            "dimensions": {
                dimension: dict.fromkeys(("pass", "fail", "unassessed", "not_applicable"), 0)
                for dimension in dimensions
            },
        }
        for category, dimensions in DIMENSIONS.items()
    }


def score_object_fidelity(pdf, evidence, epub, review=None):
    """Return privacy-safe counts for one output against frozen visual evidence."""
    data, evidence_hash = _read_json(evidence)
    pdf_hash = _sha256(pdf)
    source = data.get("source")
    if not isinstance(source, dict):
        raise ValueError("Expected a frozen evidence source")
    source_pdf = source.get("pdf", {})
    if not isinstance(source_pdf, dict):
        raise ValueError("Expected a frozen evidence PDF object")
    source_pins = [record["sha256"] for record in (source, source_pdf) if "sha256" in record]
    if not source_pins or any(pin != pdf_hash for pin in source_pins):
        raise ValueError("Frozen evidence PDF pin mismatch")
    obligations = data.get("visual_obligations")
    if not isinstance(obligations, list):
        raise ValueError("Expected a visual_obligations list")
    categories = [_category(obligation) for obligation in obligations]
    pins = {
        "pdf_sha256": pdf_hash,
        "evidence_sha256": evidence_hash,
        "epub_sha256": _sha256(epub) if epub is not None else None,
    }
    rows, reviewer, review_hash = _reviews(review, pins, categories)
    counts = _counts()
    outcomes = {True: "pass", False: "fail", None: "unassessed", "not_applicable": "not_applicable"}
    for index, category in enumerate(categories):
        item = counts[category]
        item["obligations"] += 1
        row = rows.get(index, {})
        status = row.get("status", "missing")
        item["reviews"][reviewer if status == "reviewed" else status] += 1
        if status == "reviewed":
            mode = "rendered" if row.get("rendered_review") else "non_rendered"
            item["review_modes"][mode] += 1
        for dimension, totals in item["dimensions"].items():
            totals[outcomes[row.get(dimension)]] += 1
    return {
        "version": 1,
        **pins,
        "review_sha256": review_hash,
        "reviewer_type": reviewer,
        "categories": counts,
    }


def compare_object_fidelity(
    pdf, evidence, reference_epub, candidate_epub, reference_review=None, candidate_review=None,
):
    """Return both outputs scored independently against the same source obligations."""
    return {
        "reference": score_object_fidelity(pdf, evidence, reference_epub, reference_review),
        "candidate": score_object_fidelity(pdf, evidence, candidate_epub, candidate_review),
    }


def aggregate_object_fidelity(results):
    """Sum per-output score counts across distinct frozen evidence packs."""
    counts = _counts()
    seen = set()
    for result in results:
        evidence_hash = result["evidence_sha256"]
        if evidence_hash in seen:
            raise ValueError("Duplicate evidence pack in aggregate")
        seen.add(evidence_hash)
        for category, totals in counts.items():
            source = result["categories"][category]
            totals["obligations"] += source["obligations"]
            for key in ("reviews", "review_modes"):
                for label in totals[key]:
                    totals[key][label] += source[key][label]
            for dimension, outcomes in totals["dimensions"].items():
                for outcome in outcomes:
                    outcomes[outcome] += source["dimensions"][dimension][outcome]
    return {"version": 1, "evidence_packs": len(seen), "categories": counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("epub", help="EPUB path or '-' if conversion produced no EPUB")
    parser.add_argument("review", type=Path, nargs="?")
    args = parser.parse_args()
    try:
        result = score_object_fidelity(
            args.pdf, args.evidence, None if args.epub == "-" else args.epub, args.review,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
