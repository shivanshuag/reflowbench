"""Opt-in evidence of severe truncation in stored display-equation rasters."""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from .raster_calibration import _references
from .visual_match import spine_images


# Demand a large loss and a strong pixel match at both search resolutions.
_MAX_RETAINED = 0.45
_MIN_SCORE = 0.88
_MARGIN = 0.07
_MIN_COMPLETE_SCORE = 0.96
_SCALES = tuple(2 ** (index / 8) for index in range(-16, 17))
_MAX_FFT_PIXELS = 500_000
_MAX_RASTER_PIXELS = 5_000_000


def _ink(raster):
    return ImageOps.invert(raster.flat.convert("L"))


def _bounds(ink):
    return ink.point(lambda level: 255 if level >= 40 else 0).getbbox()


def _cut_edges(ink):
    """Find hard edges that cut through separated dark features."""
    values = np.asarray(ink)
    height, width = values.shape
    edges = []
    for index, line, inner in ((0, values[0], values[1]), (height - 1, values[-1], values[-2])):
        columns = np.flatnonzero((line >= 80) & (inner >= 80))
        if len(columns) >= 8 and columns[-1] - columns[0] >= width / 4:
            edges.append(index)
    return edges


def _scaled_size(ink, factor):
    return tuple(max(1, round(dimension * factor)) for dimension in ink.size)


def _resized(ink, size):
    return np.asarray(ink.resize(size, Image.Resampling.LANCZOS)
                      .filter(ImageFilter.GaussianBlur(0.85)), dtype=float)


def _has_complete_copy(ref, candidates):
    size = _scaled_size(ref, 0.67)
    expected = _resized(ref, size)
    expected_energy = np.square(expected).sum()
    for candidate in candidates:
        ratio = ref.width * candidate.height / (ref.height * candidate.width)
        if not 0.94 <= ratio <= 1 / 0.94:
            continue
        observed = _resized(candidate, size)
        score = 2 * (expected * observed).sum() / (expected_energy + np.square(observed).sum())
        if score >= _MIN_COMPLETE_SCORE:
            return True
    return False


@dataclass
class _Search:
    pixels: np.ndarray

    @classmethod
    def from_image(cls, ink, resolution):
        width, height = _scaled_size(ink, resolution)
        return cls(np.pad(_resized(ink, (width, height)), 4))

    def __post_init__(self):
        self.spectrum = np.fft.rfft2(self.pixels)
        self.squares = np.pad(self.pixels ** 2, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        self.sums = np.pad(self.pixels, ((1, 0), (1, 0))).cumsum(0).cumsum(1)

    @staticmethod
    def _windows(integral, height, width):
        return (integral[height:, width:] - integral[:-height, width:]
                - integral[height:, :-width] + integral[:-height, :-width])

    def compare(self, candidate, factor):
        width, height = _scaled_size(candidate, factor)
        if min(height, width) < 8 or height >= self.pixels.shape[0] or width >= self.pixels.shape[1]:
            return None
        template = _resized(candidate, (width, height))
        # The valid slice excludes alignments that wrap across the FFT boundary.
        spectrum = np.fft.rfft2(template, s=self.pixels.shape, axes=(0, 1))
        cross = np.fft.irfft2(self.spectrum * spectrum.conj(), s=self.pixels.shape, axes=(0, 1))
        window_squares = self._windows(self.squares, height, width)
        scores = 2 * cross[:window_squares.shape[0], :window_squares.shape[1]] / (
            window_squares + np.square(template).sum())
        y, x = np.unravel_index(scores.argmax(), scores.shape)
        retained = self._windows(self.sums, height, width)[y, x] / self.sums[-1, -1]
        return float(scores[y, x]), float(retained), (int(x), int(y), width, height)


def _register(searches, candidate, edges):
    low, high = searches
    options = []
    for scale in _SCALES:
        match = low.compare(candidate, scale * 0.33)
        if match and match[0] >= 0.75:
            options.append((match[0], scale))
    if not options:
        return None
    _, center = max(options)
    results = []
    for offset in range(-8, 9):
        scale = center * 2 ** (offset / 96)
        matched = high.compare(candidate, scale * 0.67)
        if matched:
            results.append(matched)
    if not results:
        return None
    score, retained, (x, y, width, height) = max(results)
    if score < _MIN_SCORE - _MARGIN:
        return None
    # A crop should intersect real source strokes at the stored image boundary.
    # The same constraint rejects cuts made between rows of a complete layout.
    ink = high.pixels
    continuing = False
    for edge in edges:
        boundary = y if edge == 0 else y + height - 1
        outside = boundary - 2 if edge == 0 else boundary + 2
        if not 0 <= outside < ink.shape[0]:
            continue
        lines = ink[[boundary, outside], x:x + width]
        columns = np.flatnonzero((lines[0] >= 60) & (lines[1] >= 60))
        if len(columns) >= 5 and columns[-1] - columns[0] >= width / 4:
            continuing = True
    return score, retained, continuing


def references(pdf, graph):
    """Render only display obligations with reviewed source geometry."""
    return _references(pdf, [node for node in graph["nodes"] if node["kind"] == "display-math"],
                       keep_pixels=True)


def evidence(source, images, *, include_padded=False):
    """Return high-confidence truncation leads and abstain on ambiguous geometry."""
    sources = {}
    for record, raster in source:
        if raster.flat.width * raster.flat.height > _MAX_RASTER_PIXELS:
            continue
        ink = _ink(raster)
        if (bounds := _bounds(ink)) is not None:
            cropped = ink.crop(bounds)
            width, height = _scaled_size(cropped, 0.67)
            if (width + 8) * (height + 8) <= _MAX_FFT_PIXELS:
                sources[record["id"]] = cropped
    candidates = {False: [], True: []}
    complete_candidates = []
    for image, raster in images:
        if raster.flat.width * raster.flat.height > _MAX_RASTER_PIXELS or min(raster.flat.size) < 12:
            continue
        ink = _ink(raster)
        if (bounds := _bounds(ink)) is None:
            continue
        complete_candidates.append(ink.crop(bounds))
        axes = ((False, ink), (True, ink.transpose(Image.Transpose.TRANSPOSE)))
        edges_by_axis = [(rotated, candidate, edges) for rotated, candidate in axes
                        if (edges := _cut_edges(candidate))]
        if include_padded and not edges_by_axis:
            # White outer rows can hide cuts. Check the inferred edge only if
            # there is no physical-edge evidence in either orientation.
            for rotated, candidate in axes:
                _, top, _, bottom = _bounds(candidate)
                if bottom - top >= 12 and (top >= 2 or candidate.height - bottom >= 2):
                    window = candidate.crop((0, top, candidate.width, bottom))
                    if edges := _cut_edges(window):
                        edges_by_axis.append((rotated, window, edges))
        for rotated, candidate, edges in edges_by_axis:
            left, _, right, _ = _bounds(candidate)
            trimmed = candidate.crop((left, 0, right, candidate.height))
            candidates[rotated].append((image["image_id"], trimmed, edges))
    matches_by_image = defaultdict(dict)
    for rotated, assets in candidates.items():
        if not assets:
            continue
        for identifier, ref in sources.items():
            basis = ref.transpose(Image.Transpose.TRANSPOSE) if rotated else ref
            searches = (_Search.from_image(basis, 0.33), _Search.from_image(basis, 0.67))
            for image_id, candidate, edges in assets:
                match = _register(searches, candidate, edges)
                if match and match[0] > matches_by_image[image_id].get(identifier, (0,))[0]:
                    matches_by_image[image_id][identifier] = match
    flags = defaultdict(dict)
    for image_id, matches in matches_by_image.items():
        ranked = sorted(matches.items(), key=lambda item: item[1][0], reverse=True)
        identifier, (score, retained, continuing) = ranked[0]
        if (score >= _MIN_SCORE and retained <= _MAX_RETAINED and continuing
                and (len(ranked) == 1 or score - ranked[1][1][0] >= _MARGIN)):
            flags[identifier][image_id] = {
                "similarity": round(score, 6), "retained_ink_fraction": round(retained, 6)}
    return {identifier: matches for identifier, matches in flags.items()
            if not _has_complete_copy(sources[identifier], complete_candidates)}


def score(epub, source, obligations, *, include_padded=False):
    """Report aggregate coverage and IDs for leads without retaining image data."""
    images, issues = spine_images(epub, keep_pixels=True) if source else ([], [])
    flagged = evidence(source, images, include_padded=include_padded)
    return {"obligations": obligations, "reviewed_crops": len(source),
            "spine_rasters_examined": len(images), "extraction_issues": len(issues),
            "possible_severe_crop": len(flagged), "flagged_equations": flagged}
