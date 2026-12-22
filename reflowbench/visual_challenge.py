"""Identify pixel-preserving raster changes and evaluate associated labels."""

from collections import Counter, defaultdict

from PIL import Image, ImageChops

from .raster_calibration import KINDS, _label_claims, _references
from .visual_match import spine_images

_THRESHOLD = 24
_MIN_RETAINED = 64
_MIN_REMOVED = 12


def _max_channel(image):
    red, green, blue = image.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _ink(image):
    return _max_channel(ImageChops.invert(image))


def _ink_count(mask):
    return sum(mask.histogram()[_THRESHOLD:])


def _trim(image):
    bounds = _ink(image).getbbox()
    return image.crop(bounds) if bounds else None


def _equal(left, right):
    return left.size == right.size and ImageChops.difference(left, right).getbbox() is None


def _color_count(row):
    return len(set(zip(row[::3], row[1::3], row[2::3])))


def _edge_crop(source, candidate):
    """Find a unique exact subimage at the original pixel scale."""
    width, height = candidate.size
    stride = source.width * 3
    row_bytes = width * 3
    pixels = source.tobytes()
    candidate_pixels = candidate.tobytes()

    def row(y):
        return candidate_pixels[y * row_bytes:(y + 1) * row_bytes]

    # A nonuniform row reduces the number of exact windows we need to verify.
    sample = range(0, height, max(1, height // 8))
    anchor_y = max(sample, key=lambda y: _color_count(row(y)))
    anchor = row(anchor_y)
    if _color_count(anchor) < 2:
        return False

    found, tried = 0, 0
    for top in range(source.height - height + 1):
        line_start = (top + anchor_y) * stride
        line_end = line_start + stride
        offset = pixels.find(anchor, line_start, line_end)
        while offset >= 0:
            if (offset - line_start) % 3 == 0:
                tried += 1
                if tried > 128:
                    return False
                left = (offset - line_start) // 3
                if _equal(source.crop((left, top, left + width, top + height)), candidate):
                    found += 1
                    if found > 1:
                        return False
            offset = pixels.find(anchor, offset + 1, line_end)
    return found == 1


def _compare(source, candidate):
    source_image, source_trim, source_ink = source
    actual_image, actual_trim, actual_ink = candidate
    if source_trim is None or actual_trim is None:
        return None
    if _equal(source_trim, actual_trim):
        return "exact_pixels" if _equal(source_image, actual_image) else "equivalent_pixels"

    factor, remainder = divmod(actual_trim.width, source_trim.width)
    if (factor > 1 and not remainder and actual_trim.height == factor * source_trim.height
            and _equal(source_trim.resize(actual_trim.size, Image.Resampling.NEAREST), actual_trim)):
        return "equivalent_pixels"

    if actual_ink < _MIN_RETAINED or source_ink - actual_ink < _MIN_REMOVED:
        return None
    # Compare at unchanged coordinates when the original canvas or its ink bounds agree.
    for left, right in ((source_image, actual_image), (source_trim, actual_trim)):
        if left.size != right.size:
            continue
        changed = ImageChops.difference(left, right)
        if ImageChops.darker(_max_channel(changed), _ink(right)).getbbox() is None:
            return "blanked_pixels"
    if (actual_trim.width <= source_trim.width and actual_trim.height <= source_trim.height
            and actual_trim.size != source_trim.size and _edge_crop(source_trim, actual_trim)):
        return "cropped_pixels"
    return None


def _prepared(raster):
    return raster.flat, _trim(raster.flat), _ink_count(_ink(raster.flat))


def evidence(references, images, claims):
    """Pair uniquely identified assets before assigning label evidence."""
    refs = [(record, _prepared(raster)) for record, raster in references]
    assets = [(record, _prepared(raster)) for record, raster in images]
    intact, partial = defaultdict(list), defaultdict(list)
    for record, source in refs:
        for image, candidate in assets:
            status = _compare(source, candidate)
            if status is None:
                continue
            target = intact if status in {"exact_pixels", "equivalent_pixels"} else partial
            target[record["id"]].append((image["image_id"], status))

    reserved = {image for options in intact.values() for image, _ in options}
    choices = {record["id"]: intact.get(record["id"]) or
               [(image, status) for image, status in partial[record["id"]] if image not in reserved]
               for record, _ in refs}
    uses = Counter(image for options in choices.values() for image, _ in options)
    rows = []
    for record, _ in refs:
        identifier = record["id"]
        options = choices[identifier]
        row = {**record, "pixels": "ambiguous" if options else "unassessed", "label": "unassessed"}
        if len(options) == 1 and uses[options[0][0]] == 1:
            image, status = options[0]
            labels = claims.get(image, set())
            row.update(pixels=status, image_id=image, claimed_ids=sorted(labels))
            if labels == {identifier}:
                row["label"] = "agrees"
            elif identifier in labels:
                row["label"] = "conflicting"
            elif len(labels) == 1:
                row["label"] = "disagrees"
        rows.append(row)
    return rows


def references(pdf, graph):
    return _references(pdf, [node for node in graph["nodes"] if node["kind"] in KINDS],
                       keep_pixels=True)


def score(epub, graph, source):
    images, issues = spine_images(epub, keep_pixels=True)
    claims = _label_claims(epub, graph, images, direct_captions=True) if source and images else {}
    return {"spine_rasters": len(images), "extraction_issues": issues,
            "results": evidence(source, images, claims)}
