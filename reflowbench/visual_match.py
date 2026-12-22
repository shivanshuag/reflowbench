"""Compare frozen PDF crop proposals against standalone raster images in EPUB spines."""

import argparse
import hashlib
import io
import json
import math
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from PIL import Image, ImageChops, ImageOps, ImageStat

from .epub import _tag, _target, _visible

_GRID = 192
_MARGIN = 0.035
_REVIEW_THRESHOLD = 0.70


@dataclass
class Raster:
    size: tuple
    digest: str
    trimmed_size: tuple
    normalized: Image.Image
    thumb: Image.Image
    flat: Image.Image | None = None


def raster(image, *, keep_pixels=False):
    """Composite transparency against white and trim nearly white outer margins."""
    image = ImageOps.exif_transpose(image).convert("RGBA")
    flat = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image).convert("RGB")
    ink = ImageChops.invert(flat).split()
    mask = ImageChops.lighter(ImageChops.lighter(*ink[:2]), ink[2])
    bounds = mask.point(lambda value: 255 if value >= 24 else 0).getbbox()
    trimmed = flat.crop(bounds) if bounds else flat
    digest = hashlib.sha256(image.tobytes()).hexdigest()
    normalized = trimmed.resize((_GRID, _GRID), Image.Resampling.LANCZOS)
    thumb = normalized.resize((32, 32), Image.Resampling.BOX)
    return Raster(flat.size, digest, trimmed.size, normalized, thumb, flat if keep_pixels else None)


def spine_images(path, *, keep_pixels=False):
    """Return image occurrences in spine order plus extraction diagnostics."""
    images, issues = [], []
    with ZipFile(path) as archive:
        rootfile = ET.fromstring(archive.read("META-INF/container.xml")).find(".//{*}rootfile")
        opf = rootfile.attrib["full-path"]
        package = ET.fromstring(archive.read(opf))
        items = {node.attrib["id"]: node for node in package.findall("./{*}manifest/{*}item")}
        cache = {}
        for spine_index, entry in enumerate(package.findall("./{*}spine/{*}itemref"), 1):
            item = items[entry.attrib["idref"]]
            if "nav" in item.get("properties", "").split():
                continue
            chapter = _target(opf, item.attrib["href"])[0]
            body = ET.fromstring(archive.read(chapter)).find("{*}body")
            if body is None:
                issues.append({"chapter": chapter, "reason": "missing_body"})
                continue
            adaptive = {node for picture in body.iterfind(".//{*}picture")
                        for node in picture.iterfind(".//{*}img")}
            for index, node in enumerate(_visible(body), 1):
                if _tag(node) != "img":
                    continue
                href = node.get("src", "")
                target = _target(chapter, href) if href else None
                occurrence = {"image_id": f"{spine_index}:{index}", "chapter": chapter, "src": href}
                if target is None or target[1] or node.get("srcset") or node in adaptive:
                    issues.append({**occurrence, "reason": "unsupported_source"})
                    continue
                member = target[0]
                if member not in cache:
                    try:
                        with Image.open(io.BytesIO(archive.read(member))) as image:
                            cache[member] = (None if getattr(image, "is_animated", False)
                                             else raster(image, keep_pixels=keep_pixels))
                    except (KeyError, OSError, ValueError, Image.DecompressionBombError):
                        cache[member] = None
                record = {**occurrence, "member": member, "alt": node.get("alt", "")}
                if cache[member] is None:
                    issues.append({**record, "reason": "unreadable_raster"})
                    continue
                images.append((record, cache[member]))
    return images, issues


def _difference(left, right):
    delta = ImageChops.difference(left, right)
    totals = ImageStat.Stat(delta).sum
    return sum(totals) / (3 * 255)


def _comparison(ref, actual):
    exact = ref.size == actual.size and ref.digest == actual.digest
    if exact:
        return {"method": "exact_pixels", "score": 1.0, "difference": 0.0,
                "max_tile_difference": 0.0, "aspect_factor": 1.0}
    w1, h1 = ref.trimmed_size
    w2, h2 = actual.trimmed_size
    aspect_factor = math.exp(-abs(math.log((w1 * h2) / (w2 * h1))))
    thumb_ink = max(_difference(ref.thumb, Image.new("RGB", ref.thumb.size, "white")),
                    _difference(actual.thumb, Image.new("RGB", actual.thumb.size, "white")), 1)
    lower_bound = _difference(ref.thumb, actual.thumb) / thumb_ink
    if aspect_factor <= 0.65 or lower_bound > 0.45:
        return None
    side = _GRID // 8
    diff = ImageChops.difference(ref.normalized, actual.normalized)
    ink1 = ImageChops.invert(ref.normalized)
    ink2 = ImageChops.invert(actual.normalized)
    denominator = max(sum(ImageStat.Stat(ink1).sum), sum(ImageStat.Stat(ink2).sum), 1)
    difference = sum(ImageStat.Stat(diff).sum) / denominator
    tile_differences = []
    for y in range(0, _GRID, side):
        for x in range(0, _GRID, side):
            bounds = (x, y, x + side, y + side)
            ink = max(sum(ImageStat.Stat(ink1.crop(bounds)).sum),
                      sum(ImageStat.Stat(ink2.crop(bounds)).sum), side * side * 765 * 0.015)
            tile_differences.append(sum(ImageStat.Stat(diff.crop(bounds)).sum) / ink)
    local = max(tile_differences)
    score = aspect_factor * max(0, 1 - difference - 0.15 * min(local, 1))
    return {"method": "normalized_similarity", "score": round(score, 6),
            "difference": round(difference, 6), "max_tile_difference": round(local, 6),
            "aspect_factor": round(aspect_factor, 6)}


def match(references, images):
    """Identify unique exact matches and suggest mutually unique review candidates."""
    ranked = []
    for record, ref in references:
        pairs = []
        for image, actual in images:
            comparison = _comparison(ref, actual)
            if comparison is None or comparison["score"] < _REVIEW_THRESHOLD:
                continue
            pairs.append({**comparison, "image_id": image["image_id"],
                          "image_size_px": actual.size})
        pairs.sort(key=lambda pair: (pair["method"] != "exact_pixels", -pair["score"], pair["image_id"]))
        ranked.append(pairs)

    def plausible(pairs):
        if not pairs:
            return []
        if pairs[0]["method"] == "exact_pixels":
            return [p for p in pairs if p["method"] == "exact_pixels"]
        return [p for p in pairs if pairs[0]["score"] - p["score"] <= _MARGIN]

    exact_claims = Counter(pair["image_id"] for pairs in ranked for pair in plausible(pairs)
                           if pair["method"] == "exact_pixels")
    choices = [
        plausible(pairs if pairs and pairs[0]["method"] == "exact_pixels" else
                  [p for p in pairs if not exact_claims[p["image_id"]]])
        for pairs in ranked
    ]
    approximate_claims = Counter(pair["image_id"] for pairs in choices for pair in pairs
                                 if pair["method"] != "exact_pixels")
    results = []
    for (record, ref), pairs, options in zip(references, ranked, choices, strict=True):
        selected = None
        if not options:
            status = "ambiguous" if pairs else "no_plausible_raster"
            reason = "claimed_by_exact_match" if pairs else "image_missing_or_dissimilar"
        elif len(options) > 1:
            status, reason = "ambiguous", "multiple_plausible_images"
        else:
            candidate = options[0]
            exact = candidate["method"] == "exact_pixels"
            claims = exact_claims if exact else approximate_claims
            if claims[candidate["image_id"]] > 1:
                status, reason = "ambiguous", "image_claimed_by_multiple_references"
            else:
                selected = candidate["image_id"]
                status, reason = "exact_pixels", "unique_exact_pixels"
                if not exact:
                    status = "review"
                    if candidate["difference"] <= 0.16 and candidate["max_tile_difference"] <= 0.45:
                        reason = "scale_margin_or_rendering_difference"
                    elif candidate["aspect_factor"] < 0.91:
                        reason = "possible_clipping_or_resizing"
                    else:
                        reason = "possible_local_content_change"
        results.append({**record, "reference_size_px": ref.size, "status": status, "reason": reason,
                        "selected_image_id": selected, "plausible_count": len(options),
                        "plausible_image_ids": [p["image_id"] for p in options],
                        "candidates": pairs[:5]})
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("epubs", nargs="+", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--frozen", type=Path, help="Evaluate only crops accepted by a source review")
    args = parser.parse_args(argv)
    payload = args.manifest.read_bytes()
    manifest = json.loads(payload)
    manifest_digest = hashlib.sha256(payload).hexdigest()
    roots = manifest["source_pins"]
    references = {pin["candidate_id"]: [] for pin in roots} if isinstance(roots, list) else {
        candidate: [] for candidate in roots
    }
    proposals = manifest["proposals"]
    frozen_digest = reviewer_kind = None
    if args.frozen:
        from .visual_freeze import ATTESTATION, DECISIONS, POLICY

        frozen_bytes = args.frozen.read_bytes()
        frozen = json.loads(frozen_bytes)
        reviewer_kind = frozen.get("reviewer_kind")
        if (
            frozen.get("manifest_sha256") != manifest_digest
            or frozen.get("scope") != "source-preview"
            or frozen.get("schema_version") != 1
            or frozen.get("policy_version") != POLICY
            or frozen.get("attestation") != ATTESTATION
            or reviewer_kind not in {"human", "machine"}
        ):
            parser.error("Frozen decisions must identify this source manifest and review policy")
        originals = {row["proposal_id"]: row for row in proposals}
        preview_ids = set(manifest["preview_ids"])
        seen, accepted = set(), []
        for row in frozen["items"]:
            proposal = row["proposal"]
            key = proposal["proposal_id"]
            if key in seen or key not in preview_ids or originals.get(key) != proposal:
                parser.error("Frozen decisions contain a duplicate or mismatched preview crop")
            if row["decision"] not in DECISIONS:
                parser.error("Frozen decisions contain an invalid decision")
            seen.add(key)
            if row["decision"] == "accept":
                accepted.append(proposal)
        if seen != preview_ids:
            parser.error("Frozen decisions must cover exactly the preview scope")
        proposals = accepted
        frozen_digest = hashlib.sha256(frozen_bytes).hexdigest()
    for epub in args.epubs:
        if epub.stem not in references:
            parser.error(f"No source pin for EPUB stem {epub.stem}")
    source_root = args.manifest.parent.resolve()
    for record in proposals:
        crop_path = (source_root / record["crop_path"]).resolve()
        if not crop_path.is_relative_to(source_root):
            raise ValueError(f"Crop path escapes manifest directory: {record['crop_path']}")
        crop = crop_path.read_bytes()
        if hashlib.sha256(crop).hexdigest() != record["sha256"]:
            raise ValueError(f"Crop digest mismatch for {record['candidate_id']}")
        with Image.open(io.BytesIO(crop)) as image:
            references[record["candidate_id"]].append((record, raster(image)))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    failures = 0
    output_names = set()
    for epub in args.epubs:
        output_name = f"{epub.parent.name}-{epub.stem}.json"
        if output_name in output_names:
            parser.error(f"Duplicate output name {output_name}")
        output_names.add(output_name)
        report = {"schema_version": 1, "epub": str(epub),
                  "manifest_sha256": manifest_digest, "frozen_sha256": frozen_digest,
                  "reviewer_kind": reviewer_kind,
                  "scope": "accepted_source_preview" if args.frozen else "unreviewed_proposals"}
        try:
            with epub.open("rb") as stream:
                report["epub_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
            if not references[epub.stem]:
                report.update(status="uncovered", counts={}, results=[])
            else:
                images, issues = spine_images(epub)
                results = match(references[epub.stem], images)
                report.update(status="compared", images=[record for record, _ in images],
                              extraction_issues=issues, results=results,
                              counts=dict(Counter(row["status"] for row in results)))
        except (BadZipFile, ET.ParseError, KeyError, OSError, ValueError) as error:
            report["error"] = str(error)
            failures += 1
        (args.output_dir / output_name).write_text(json.dumps(report, indent=2) + "\n")
        print(f"{epub}: {report.get('counts', report.get('error'))}")
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
