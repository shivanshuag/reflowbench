"""Verify unit-level raster and selectable evidence against frozen native EPUBs."""

import argparse
from collections import Counter
import json
from pathlib import Path
from zipfile import ZipFile

from .content_alignment import _occurrences, align
from .content_evidence import _chapters
from .editorial import digest, load_plan
from .epub import _label, read_epub
from .raster_text import _image_hashes, _json
from scripts.reviewed_comparison import output


SIDES = {"baseline": "calibre", "candidate": "vermicell"}
ABSENCE_CHECKS = ["source_region", "complete_selectable_stream", "all_spine_chapters",
                  "all_rendered_media_and_cover"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def epub_evidence(path):
    with ZipFile(path) as archive:
        spine = {name: digest(archive.read(name)) for name, _ in _chapters(archive)}
    return _label(read_epub(path)["text"]), spine, _image_hashes(path.read_bytes())


def findings(units, unresolved, text, spine, images, review):
    """Check traceable attestations. Counts never promote an unmatched unit to absent."""
    require(len(set(unresolved)) == len(unresolved), "Duplicate unresolved unit")
    actual = Counter(text.split())
    phrases = {unit["id"]: unit["text"] for unit in units}
    residual = set(unresolved)
    exact = {}
    for identifier in unresolved:
        spans = [list(span) for span in _occurrences(phrases[identifier], text)]
        if spans:
            exact[identifier] = spans
    counts = Counter(dict.fromkeys(("raster_full", "visible_only_witness",
                                    "raster_partial", "reviewed_absent", "unresolved"), 0))
    for row in review:
        identifier, status = row["id"], row["status"]
        require(identifier in residual, "Expected a unique unresolved unit")
        residual.remove(identifier)
        if status in {"raster_full", "raster_partial"}:
            require(row["image"] in images and images[row["image"]] == row["image_sha256"],
                    "Raster locator or SHA-256 mismatch")
            require(set(row) == {"id", "status", "image", "image_sha256"},
                    "Unexpected raster fields")
            if status == "raster_full" and identifier not in exact:
                counts["visible_only_witness"] += 1
        elif status == "reviewed_absent":
            require(bool(spine) and row.get("spine_sha256") == spine
                    and row.get("checks") == ABSENCE_CHECKS,
                    "Absence requires an exhaustive review of the source and output")
            require(identifier not in exact
                    and any(token not in actual for token in phrases[identifier].split()),
                    "Selectable evidence contradicts an absence attestation")
            require(row.get("raster_sha256") == images,
                    "Absence review must inventory every referenced raster")
            require(set(row) == {"id", "status", "checks", "spine_sha256", "raster_sha256"},
                    "Unexpected absence fields")
        else:
            raise ValueError("Unknown review decision")
        counts[status] += 1
    counts["unresolved"] = len(residual - exact.keys())
    return dict(counts) | {
        "unassigned_exact_occurrences": dict(sorted(exact.items())),
        "required_tokens": sum(len(unit["text"].split()) for unit in units),
        "shared_tokens": (actual & Counter(token for unit in units
                                           for token in unit["text"].split())).total(),
    }


def examine(identifier, alignment_dir, packs, pdfs, pilot, reviews):
    pack = packs / identifier
    data = {
        "alignment": (alignment_dir / identifier / "alignment.json").read_bytes(),
        "plan": (pack / "plan.json").read_bytes(),
        "reference": (pack / "reference.txt").read_bytes(),
        "pdf": (pdfs / f"{identifier}.pdf").read_bytes(),
    }
    hashes = {name: digest(value) for name, value in data.items()}
    alignment = _json(data["alignment"])
    frozen = alignment["summary"]
    require(frozen["id"] == identifier, "Frozen identifier mismatch")
    require(all(hashes[key] == frozen["source_sha256"][key] for key in ("plan", "reference", "pdf")),
            "Frozen source SHA-256 mismatch")
    _, elements, order = load_plan(data["reference"], _json(data["plan"]), data["pdf"])
    units = alignment["units"]
    unit_ids = {unit["id"] for unit in units}
    require(units == [{"id": key, "text": elements[key]["phrase"]} for key in order if key in unit_ids]
            and len(order) - len(units) == frozen["excluded_text_units"], "Frozen units differ from plan")
    sides = {}
    for side, converter in SIDES.items():
        path, artifact = output(pilot / converter, identifier)
        require(artifact == frozen[side]["artifact"], "Frozen output SHA-256 mismatch")
        state = alignment["sides"][side]
        review = reviews.get(side, [])
        if path is None:
            require(state["refused"] and not review and not state["output"]
                    and set(state["refused_ids"]) == unit_ids, "Invalid refused state")
            sides[side] = {"artifact": artifact, "refused_units": len(units)}
            continue
        text, spine, images = epub_evidence(path)
        require(not state["refused"] and text == state["output"], "Frozen selectable stream mismatch")
        recomputed = align(units, text)
        require(recomputed == state["alignment"], "Frozen alignment differs from recomputation")
        sides[side] = {
            "artifact": artifact,
            "selectable_matched": len(recomputed["matches"]),
            "alignment_unresolved": len(recomputed["unresolved"]),
            "review": sorted(review, key=lambda row: row["id"]),
            **findings(units, recomputed["unresolved"], text, spine, images, review),
        }
    return {"id": identifier, "sha256": hashes, "units": len(units), "sides": sides}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("record", "alignment-dir", "packs", "pdfs", "pilot"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    record = _json(args.record.read_bytes())
    ids = (args.pilot / "ids").read_text().splitlines()
    require(record["version"] == 1 and len(ids) == len(set(ids)) == 25, "Expected original pilot IDs")
    require([row["id"] for row in record["documents"]] == ids, "Cohort IDs differ")
    for row in record["documents"]:
        reviews = {side: row["sides"][side].get("review", []) for side in SIDES}
        calculated = examine(row["id"], args.alignment_dir, args.packs, args.pdfs, args.pilot, reviews)
        require(calculated == row, f"Recorded evidence differs for {row['id']}")
    print(json.dumps({"verified_documents": len(ids)}))


if __name__ == "__main__":
    main()
