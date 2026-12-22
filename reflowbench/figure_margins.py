"""Propose review of missed figures with a separate, narrow raster edge strip."""

from collections import Counter, defaultdict
from math import ceil

from PIL import ImageChops

from .visual_match import _REVIEW_THRESHOLD, _comparison, raster


def _edge_crops(image):
    red, green, blue = ImageChops.invert(image).split()
    mask = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    mask = mask.point(lambda level: 255 if level >= 24 else 0)
    bounds = mask.getbbox()
    if bounds is None:
        return
    ink = mask.crop(bounds)
    for axis, projection in enumerate(ink.getprojection()):
        length = len(projection)
        gutter_min = ceil(0.03 * length)
        start = None
        for stop, occupied in enumerate(projection):
            if not occupied:
                if start is None:
                    start = stop
                continue
            if start is None:
                continue
            if stop - start >= gutter_min:
                sides = ((0, start, stop, length), (stop, length, 0, start))
                for strip_start, strip_stop, main_start, main_stop in sides:
                    if strip_stop - strip_start > 0.15 * length:
                        continue
                    strip = list((0, 0, *ink.size))
                    strip[axis], strip[axis + 2] = strip_start, strip_stop
                    extent = ink.crop(strip).getbbox()
                    across = 1 - axis
                    if extent[across + 2] - extent[across] < 0.50 * ink.size[across]:
                        continue
                    main = list(bounds)
                    main[axis] = bounds[axis] + main_start
                    main[axis + 2] = bounds[axis] + main_stop
                    edge = (("left", "right"), ("top", "bottom"))[axis][strip_start != 0]
                    yield {
                        "edge": edge,
                        "main_box_px": main,
                        "gutter_width_px": stop - start,
                        "strip_width_px": strip_stop - strip_start,
                    }, raster(image.crop(main))
            start = None


def _strict(comparison):
    # Use the same tolerances as the guarded embedded-PDF appearance check.
    return (comparison is not None and comparison["difference"] <= 0.06
            and comparison["max_tile_difference"] <= 0.35
            and comparison["aspect_factor"] >= 0.96)


def diagnose(references, images, baseline):
    """Return supplemental evidence for each no-plausible-raster baseline row.

    Reference triples and image pairs follow the Round 56 checker conventions.
    Image rasters must retain composited pixels. Baseline decisions are untouched.
    """
    outcomes = {node: {"outcome": "no_candidate"} for node, result in baseline.items()
                if result["status"] == "no_plausible_raster"}
    if not outcomes:
        return outcomes
    claimed = {row["selected_image_id"] for row in baseline.values() if row.get("selected_image_id")}
    by_node = defaultdict(list)
    by_image = defaultdict(set)
    for image, actual in images:
        image_id = image["image_id"]
        for record, rendered, _ in references:
            comparison = _comparison(rendered, actual)
            if comparison is not None and comparison["score"] >= _REVIEW_THRESHOLD:
                claimed.add(image_id)
                break
        for crop, main in _edge_crops(actual.flat):
            for record, rendered, original in references:
                comparison = _comparison(rendered, main)
                source = "rendered_pdf_crop"
                if not _strict(comparison) and original is not None:
                    comparison = _comparison(original, main)
                    source = "guarded_embedded_raster"
                if _strict(comparison):
                    node = record["node"]
                    by_image[image_id].add(node)
                    by_node[node].append({**crop, **comparison, "image_id": image_id,
                                          "reference": source})

    counts = Counter((image.size, image.digest) for _, image in images)
    fingerprints = {record["image_id"]: (image.size, image.digest) for record, image in images}
    for node in outcomes:
        matches = by_node[node]
        if not matches:
            continue
        image_id = matches[0]["image_id"]
        if len(matches) > 1 or len(by_image[image_id]) > 1 or counts[fingerprints[image_id]] > 1:
            outcomes[node] = {"outcome": "ambiguous_candidate"}
        elif image_id in claimed:
            outcomes[node] = {"outcome": "claimed_candidate"}
        else:
            outcomes[node] = {"outcome": "suggest_review", **matches[0]}
    return outcomes
