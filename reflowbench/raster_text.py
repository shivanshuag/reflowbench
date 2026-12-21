"""Verify separately reviewed, unit-level raster evidence for two frozen outputs."""

import argparse
import json
from collections import Counter
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from .content_alignment import align
from .content_evidence import _chapters
from .editorial import digest, load_plan, unique_fields
from .epub import _tag, _target, _visible


def _json(data):
    return json.loads(data, object_pairs_hook=unique_fields)


def _raster(data):
    return (data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a"))
            or (data.startswith(b"RIFF") and data[8:12] == b"WEBP"))


def _image_hashes(epub):
    with ZipFile(BytesIO(epub)) as archive:
        if len(set(archive.namelist())) != len(archive.namelist()):
            raise ValueError("Duplicate EPUB member")
        images = set()
        for chapter, body in _chapters(archive):
            for node in _visible(body):
                if _tag(node) == "img" and node.get("src"):
                    target = _target(chapter, node.get("src"))
                    if target and not target[1]:
                        images.add(target[0])
        hashes = {}
        for path in images.intersection(archive.namelist()):
            data = archive.read(path)
            if _raster(data):
                hashes[path] = digest(data)
        return hashes


def review_side(epub, units, side, review):
    """Count explicit full and partial visual attestations for unmatched IDs."""
    if digest(epub) != review["epub_sha256"]:
        raise ValueError("Review EPUB SHA-256 mismatch")
    if side["refused"]:
        raise ValueError("A refused output cannot receive raster credit")
    ids = {unit["id"] for unit in units}
    if len(ids) != len(units):
        raise ValueError("Expected unique alignment unit IDs")
    alignment = align(units, side["output"])
    if alignment != side["alignment"]:
        raise ValueError("Stored alignment differs from recomputed alignment")
    unresolved = set(alignment["unresolved"])
    hashes = _image_hashes(epub)
    seen = set()
    counts = Counter()
    for row in review["units"]:
        identifier = row["id"]
        if identifier not in unresolved or identifier in seen:
            raise ValueError(f"Expected a unique unresolved alignment unit: {identifier}")
        seen.add(identifier)
        if hashes.get(row["image"]) != row["image_sha256"] or row["image"] not in hashes:
            raise ValueError(f"Image is absent from EPUB spine or its SHA-256 differs: {row['image']}")
        status = row["status"]
        if status not in {"full", "partial"}:
            raise ValueError(f"Unknown raster review status: {status}")
        counts[status] += 1
    return {
        "alignment_units": len(units),
        "selectable_matched_units": len(alignment["matches"]),
        "alignment_unresolved_units": len(unresolved),
        "reviewed_raster_full_units": counts["full"],
        "reviewed_raster_partial_units": counts["partial"],
        "unreviewed_unresolved_units": len(unresolved - seen),
    }


def evaluate(review, alignment, plan, reference, pdf, epubs):
    """Bind the recorded review to the exact inputs and recalculate the summary."""
    if type(review.get("version")) is not int or review["version"] != 1:
        raise ValueError("Unsupported raster review version")
    for key, data in (("alignment", alignment), ("plan", plan), ("reference", reference), ("pdf", pdf)):
        if review[f"{key}_sha256"] != digest(data):
            raise ValueError(f"Review {key} SHA-256 mismatch")
    _, elements, order = load_plan(reference, _json(plan), pdf)
    alignment = _json(alignment)
    units = alignment["units"]
    by_id = {unit["id"]: unit["text"] for unit in units}
    if units != [{"id": key, "text": elements[key]["phrase"]} for key in order if key in by_id]:
        raise ValueError("Alignment units differ from the reviewed reference plan")
    sides = {"baseline", "candidate"}
    if any(set(mapping) != sides for mapping in (review["sides"], alignment["sides"], epubs)):
        raise ValueError("Expected paired baseline and candidate review")
    return {
        side: review_side(epubs[side], units, alignment["sides"][side], review["sides"][side])
        for side in sorted(sides)
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("review", "alignment", "plan", "reference", "pdf", "baseline", "candidate"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    review = _json(args.review.read_bytes())
    result = evaluate(
        review, args.alignment.read_bytes(), args.plan.read_bytes(),
        args.reference.read_bytes(), args.pdf.read_bytes(),
        {side: getattr(args, side).read_bytes() for side in ("baseline", "candidate")},
    )
    if "results" in review and result != review["results"]:
        raise ValueError("Recorded raster pilot results differ from verified counts")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
