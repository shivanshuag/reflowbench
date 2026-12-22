"""Opt-in visual leads for substituted display-equation rasters."""

from collections import Counter

import numpy as np
from PIL import Image, ImageFilter

from . import display_crop


_MAX_PIXELS = 500_000
_REGISTRATION_PAD = 4


def _trim(raster):
    if raster.flat is None:
        raise ValueError("Equation image diagnostics require raster(..., keep_pixels=True)")
    ink = display_crop._ink(raster)
    bounds = display_crop._bounds(ink)
    if bounds is None:
        return None
    ink = ink.crop(bounds)
    if min(ink.size) < 12 or ink.width * ink.height > _MAX_PIXELS:
        return None
    return ink


def _close_change(source, candidate):
    """Require strongly localized disagreement after registering two otherwise similar rasters."""
    aspect = source.width * candidate.height / (source.height * candidate.width)
    if not 0.94 <= aspect <= 1 / 0.94:
        return None
    same_scale = all(abs(a - b) <= 2 for a, b in zip(source.size, candidate.size))
    expected = np.asarray(source.filter(ImageFilter.GaussianBlur(0.7)), dtype=float) / 255
    observed = candidate if same_scale else candidate.resize(source.size, Image.Resampling.LANCZOS)
    observed = np.asarray(observed.filter(ImageFilter.GaussianBlur(0.7)), dtype=float) / 255

    pad = _REGISTRATION_PAD
    expected = np.pad(expected, pad)
    best, residual = float("inf"), None
    height, width = observed.shape
    for y in range(pad - 2, pad + 3):
        for x in range(pad - 2, pad + 3):
            aligned = np.zeros_like(expected)
            aligned[y:y + height, x:x + width] = observed
            delta = np.abs(expected - aligned)
            cost = float(delta.sum())
            if cost < best:
                best, residual = cost, delta
    difference = best / max(expected.sum(), observed.sum())
    if difference > 0.16:
        return None
    ys, xs = np.nonzero(residual >= 0.27)
    if len(xs) < 12:
        return None
    # Include the antialiased edge around the strong residual.
    left, right = max(0, xs.min() - 2), min(residual.shape[1], xs.max() + 3)
    top, bottom = max(0, ys.min() - 2), min(residual.shape[0], ys.max() + 3)
    region = (right - left) * (bottom - top) / (source.width * source.height)
    concentrated = residual[top:bottom, left:right].sum() / best
    if region > 0.12 or concentrated < 0.70:
        return None
    return {"ink_difference": round(float(difference), 6),
            "change_region_fraction": round(float(region), 6)}


def _wholesale_change(source, candidate):
    # A broad, low-resolution mismatch is insufficient when the candidate
    # contains an identifiable source fragment, or the source fits inside it.
    thumbnail_size = (32, 32)
    expected, observed = (np.asarray(ink.resize(thumbnail_size, Image.Resampling.LANCZOS),
                                    dtype=float) for ink in (source, candidate))
    difference = np.abs(expected - observed).sum() / max(expected.sum(), observed.sum())
    if difference < 1.15:
        return None
    for larger, smaller in ((source, candidate), (candidate, source)):
        searches = (display_crop._Search.from_image(larger, 0.33),
                    display_crop._Search.from_image(larger, 0.67))
        match = display_crop._register(searches, smaller, [])
        if match and match[0] >= 0.88:
            return None
    return {"thumbnail_ink_difference": round(float(difference), 6)}


def diagnose(references, images, *, anchors=None):
    """Return image review leads without changing crop, fidelity or placement scores.

    Input references and images use the same raster pairs as visual_match.match.
    An anchor maps a source obligation to the ID of an output formula occurrence
    whose corresponding location has been established independently of the raster
    comparison. Unanchored inventories can support only a unique local-change lead.
    """
    anchors = anchors or {}
    sources = {record["id"]: _trim(raster) for record, raster in references}
    candidates = {record["image_id"]: _trim(raster) for record, raster in images}
    if len(sources) != len(references) or len(candidates) != len(images):
        raise ValueError("Equation image diagnostics require distinct obligation and occurrence IDs")
    if (not anchors.keys() <= sources.keys() or not set(anchors.values()) <= candidates.keys()
            or len(set(anchors.values())) != len(anchors)):
        raise ValueError("Equation image anchors must identify distinct known formula occurrences")
    complete = set()
    local = {}
    local_claims = Counter()
    for identifier, source in sources.items():
        if source is None:
            continue
        for image_id, candidate in candidates.items():
            if candidate is None:
                continue
            if source.size == candidate.size and source.tobytes() == candidate.tobytes():
                complete.add(identifier)
                continue
            if result := _close_change(source, candidate):
                local.setdefault(identifier, {})[image_id] = result
                local_claims[image_id] += 1
    result = {}
    for identifier, source in sources.items():
        if source is None:
            continue
        alternatives = local.get(identifier, {})
        if identifier in anchors:
            image_id = anchors[identifier]
            candidate = candidates[image_id]
            if candidate is None:
                continue
            if evidence := alternatives.get(image_id):
                result[identifier] = {"image_id": image_id, "position": "anchored",
                                      "kind": "possible_close_substitution", **evidence}
            elif identifier not in complete and (evidence := _wholesale_change(source, candidate)):
                result[identifier] = {"image_id": image_id, "position": "anchored",
                                      "kind": "possible_wholesale_replacement", **evidence}
        elif identifier not in complete and len(alternatives) == 1:
            image_id, evidence = next(iter(alternatives.items()))
            if image_id not in anchors.values() and local_claims[image_id] == 1:
                result[identifier] = {"image_id": image_id, "position": "unanchored",
                                      "kind": "possible_close_substitution", **evidence}
    return result
