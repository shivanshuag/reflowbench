"""Generate and score original equation-raster transfer controls in memory."""

import argparse
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageOps
import pymupdf
import typst

from reflowbench import display_crop, visual_match

_FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuMathTeXGyre.ttf")
_DEFAULT_MATH = "New Computer Modern Math"
_ALTERNATE_MATH = "DejaVu Math TeX Gyre"
_DISTRACTOR = "beta(z) = integral_2^7 (q + 19)^4 dif q"
_FOREIGN = "zeta(p, q) = product_(j=2)^11 frac(p + 21j, q - j)"


@dataclass(frozen=True)
class Document:
    name: str
    expression: str
    replaced: str
    replacement: str
    axis: int
    start: float
    source_style: str = ""


def _documents():
    yield "development", Document(
        "aligned-chain", r"a_1 &= frac(4 z + 8, 31) \ a_2 &= sqrt(21 - z^3) "
        r"\ a_3 &= 9 cos(z/7) \ a_4 &= z^2 + 4^z", "+ 8", "- 8", 0, 0.17,
        "#set text(size: 18pt)",
    )
    yield "development", Document(
        "coefficient-matrix", "M = mat(17, -12, 7, 14; 6, 8, 19, 9; 11, 24, 15, 3; 28, 4, 5, 19)",
        "24", "42", 1, 0.26, "#set math.mat(gap: 0.4em)",
    )
    yield "development", Document(
        "piecewise-rate", 'j(v) = cases(7 + 9v & "below" 3, 6v - 11 & "above" 5, 2v + 11 & "otherwise")',
        "7 + 9v", "7 - 9v", 0, 0.39, "#set math.cases(gap: 0.5em)",
    )
    yield "validation", Document(
        "nested-fraction",
        "F(w) = frac(5 + 7w, 17 + frac(11 - w, 8 + frac(3w, 14 + w^2)))",
        "14 + w^2", "14 - w^2", 0, 0.31, "#set text(size: 21pt)",
    )
    yield "validation", Document(
        "annotated-identity",
        'underbrace(13 a + 21 b + 34 c, "input") = overbrace(4d - 17e, "output")',
        "34 c", "43 c", 1, 0.17, "#set text(size: 15pt)",
    )
    yield "validation", Document(
        "summation-series",
        "S = sum_(k=3)^17 frac(k^2 + 2k, k^3 - 7) + sum_(n=5)^21 frac((-1)^n, n + 13)",
        "k^3 - 7", "k^3 + 7", 0, 0.57,
    )
    yield "validation", Document(
        "diagonal-operator",
        'D = mat(delim: "|", 23, 0, 0; 0, -18, 0; 0, 0, 34) + 9 I_3',
        "-18", "-81", 1, 0.37, "#set math.mat(row-gap: 0.9em, column-gap: 0.2em)",
    )
    yield "validation", Document(
        "vector-field",
        "bold(V)(x, y, z) = vec(7x^2 - 11 y z, 13y^2 + 3 x z, 19 x y z - sqrt(23 + z^4))",
        "7x^2", "7x^3", 0, 0.27, "#set math.vec(gap: 0.34em)",
    )
    yield "validation", Document(
        "long-polynomial",
        "P(s) = 31s^9 - 5s^7 + 22s^5 - 17s^3 + 19s^2 - 13s + 37",
        "- 13s", "+ 13s", 1, 0.44, "#set text(size: 16pt)",
    )
    yield "holdout", Document(
        "weighted-quotient",
        "W(n) = frac(binom(n, 3) + binom(n, 5), 2^n - binom(n, 7))",
        "binom(n, 5)", "binom(n, 6)", 0, 0.33, "#set text(size: 17pt)",
    )
    yield "holdout", Document(
        "mixed-norm-bound",
        "sqrt(9 x^2 + 13 y^2) <= norm(A x + B y) <= 27 abs(x + 11y)",
        "<= 27", ">= 27", 1, 0.29, "#set text(size: 23pt)",
    )
    yield "holdout", Document(
        "two-branch-transform",
        r"sin(7t) &= 3 sin(t) - 4 sin(t)^3 \ cos(9t) &= 5 cos(t)^3 - 2 cos(t)",
        "- 4", "+ 4", 0, 0.24, "#set par(leading: 0.25em)",
    )
    yield "holdout", Document(
        "derivative-with-limits",
        "frac(d, d t) integral_(-11)^(5 t) frac(2 + x, 1 + x^2) dif x = frac(10 + 25 t, 1 + 25 t^2)",
        "25 t^2", "15 t^2", 1, 0.52, "#set text(size: 19pt)",
    )


@lru_cache(maxsize=64)
def _render(expression, style, scale, font=None):
    source = (
        '#set page(width: auto, height: auto, margin: 11pt)\n'
        f'#set text(size: 20pt)\n{style}\n'
        f'#show math.equation: set text(font: "{_ALTERNATE_MATH if font else _DEFAULT_MATH}")\n'
        f'$ {expression} $'
    )
    options = {"font_paths": [str(font.parent)]} if font else {}
    pdf, warnings = typst.compile_with_warnings(
        source.encode("utf-8"), ignore_system_fonts=True, timestamp=1767225600, **options,
    )
    if warnings:
        raise ValueError(f"Rendering warnings: {warnings}")
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        pixels = document[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB)
        return Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)


def _tight(image):
    ink = ImageOps.invert(image.convert("L"))
    return image.crop(ink.point(lambda value: 255 if value >= 40 else 0).getbbox())


def _clip(image, axis, start):
    # Select a fixed ink interval, independent of the diagnostics. Different
    # shapes, directions and offsets test cuts both through and between strokes.
    ink = np.asarray(ImageOps.invert(image.convert("L")))
    profile = ink.sum(axis=1 - axis)
    cumulative = np.cumsum(profile)
    size = cumulative[-1]
    low, high = (int(np.searchsorted(cumulative, part * size)) for part in (start, start + 0.30))
    if axis == 0:
        clipped = image.crop((0, low, image.width, high))
    else:
        clipped = image.crop((low, 0, high, image.height))
    fraction = round(float(np.asarray(ImageOps.invert(clipped.convert("L"))).sum() / size), 6)
    if not 0.20 <= fraction <= 0.40:
        raise ValueError(f"Expected a severe crop, got retained ink fraction {fraction}")
    return clipped, fraction


def _resize(image, scale):
    size = tuple(max(1, round(dimension * scale)) for dimension in image.size)
    return image.resize(size, Image.Resampling.LANCZOS)


def _pad(image, width):
    return ImageOps.expand(image, (width * 2, width, width // 2, width * 3), fill="white")


def _epub(images):
    """Package raster occurrences in spine order, reusing repeated assets."""
    stream = BytesIO()
    members = {}
    assets, body = [], []
    with ZipFile(stream, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", '<container version="1.0" '
                         'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                         '<rootfile full-path="book.opf" media-type="application/oebps-package+xml"/>'
                         '</rootfiles></container>')
        for image in images:
            if id(image) not in members:
                basename = f"raster-{len(members) + 1}.png"
                members[id(image)] = basename
                buffer = BytesIO()
                image.save(buffer, format="PNG")
                archive.writestr(basename, buffer.getvalue())
                assets.append(f'<item id="image-{len(members)}" href="{basename}" media-type="image/png"/>')
            body.append(f'<p><img src="{members[id(image)]}" alt=""/></p>')
        archive.writestr("chapter.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml">'
                         '<head><title>Equation controls</title></head><body>'
                         f'{"".join(body)}</body></html>')
        archive.writestr("nav.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml" '
                         'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Contents</title></head>'
                         '<body><nav epub:type="toc"><ol><li><a href="chapter.xhtml">Equation controls</a>'
                         '</li></ol></nav></body></html>')
        archive.writestr("book.opf", '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
                         'unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                         '<dc:identifier id="uid">urn:reflowbench:crop-transfer</dc:identifier>'
                         '<dc:title>Equation controls</dc:title><dc:language>en</dc:language>'
                         '<meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata>'
                         '<manifest><item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/>'
                         '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
                         f'{"".join(assets)}</manifest><spine><itemref idref="chapter"/></spine></package>')
    return stream


def _cases(document, font, *, include_positions=False):
    source = _render(document.expression, document.source_style, 2)
    distractor = _render(_DISTRACTOR, "", 2)
    foreign = _render(_FOREIGN, "", 2)
    references = [
        ({"id": identifier}, visual_match.raster(image, keep_pixels=True))
        for identifier, image in (("formula", source), ("distractor", distractor))
    ]
    crop, retained = _clip(source, document.axis, document.start)
    tight = _tight(source)
    wrong = _render(document.expression.replace(document.replaced, document.replacement, 1),
                    document.source_style, 2)
    alternate_font = _render(document.expression, document.source_style, 2.15, font)
    layout = _render(document.expression, document.source_style + "\n"
                     "#set par(leading: 1.2em)\n#set math.mat(gap: 0.95em)\n"
                     "#set math.cases(gap: 1.1em)\n", 1.75)
    scaled = _resize(crop, 0.74 if document.axis == 0 else 1.57)
    cases = [
        ("unchanged", "faithful", (source, distractor)),
        ("tight_asymmetric_padding", "faithful", (_pad(tight, 17), distractor)),
        ("changed_scale", "faithful", (_resize(source, 1.43), distractor)),
        ("changed_spacing", "faithful", (layout, distractor)),
        ("changed_font", "faithful", (alternate_font, distractor)),
        ("displaced", "faithful", (distractor, foreign, _pad(tight, 21))),
        ("complete_repeated", "faithful", (distractor, source, source)),
        ("complete_and_clipped", "faithful", (crop, distractor, _pad(_resize(source, 0.82), 12))),
        ("clipped", "crop", (crop, distractor)),
        ("clipped_padded", "crop", (_pad(crop, 14), distractor)),
        ("clipped_scaled", "crop", (scaled, distractor)),
        ("clipped_scaled_padded", "crop", (distractor, _pad(scaled, 19))),
        ("clipped_repeated_displaced", "crop", (distractor, crop, foreign, crop)),
        ("local_substitution", "replacement", (wrong, distractor)),
        ("wrong_formula", "replacement", (foreign, distractor)),
        ("wrong_formula_repeated", "replacement", (distractor, foreign, foreign)),
    ]
    if include_positions:
        # Fixture construction supplies the corresponding formula location.
        # Displacement and repeated crops without a unique location have no anchor.
        positions = (0, 0, 0, 0, 0, None, None, None, 0, 0, 0, 1, None, 0, 0, 1)
        cases = [(*case, position) for case, position in zip(cases, positions, strict=True)]
    return references, cases, retained


def _assess(document, font, *, wrong_images=False):
    references, cases, retained = _cases(document, font, include_positions=wrong_images)
    if wrong_images:
        from reflowbench.equation_images import diagnose
    rows = []
    for variant, expected, rasters, *position in cases:
        images, issues = visual_match.spine_images(_epub(rasters), keep_pixels=True)
        if issues or len(images) != len(rasters):
            raise ValueError(f"Invalid synthetic EPUB: {issues}")
        compared = {row["id"]: row for row in visual_match.match(references, images)}
        baseline = display_crop.evidence(references, images)
        padded = display_crop.evidence(references, images, include_padded=True)
        row = {
            "variant": variant,
            "expected": expected,
            "legacy_crop_flags": sorted(baseline),
            "padded_crop_flags": sorted(padded),
            "visual_match_status": compared["formula"]["status"],
            "visual_match_reason": compared["formula"]["reason"],
            "visual_crop_flags": sorted(key for key, row in compared.items()
                                        if row["reason"] == "possible_clipping_or_resizing"),
            "visual_content_flags": sorted(key for key, row in compared.items()
                                           if row["reason"] == "possible_local_content_change"),
        }
        if wrong_images:
            anchored = position[0] is not None
            anchors = {"formula": images[position[0]][0]["image_id"]} if anchored else {}
            unanchored_leads = diagnose(references, images)
            anchored_leads = ({key: evidence for key, evidence in
                               diagnose(references, images, anchors=anchors).items()
                               if evidence["position"] == "anchored"} if anchored else {})
            row.update(
                image_position_evidence=anchors,
                wrong_image_unanchored=unanchored_leads,
                wrong_image_anchored=anchored_leads,
                wrong_image_unanchored_flags=sorted(unanchored_leads),
                wrong_image_anchored_flags=sorted(anchored_leads),
            )
        rows.append(row)
    return {"id": document.name, "clip_axis": ["rows", "columns"][document.axis],
            "clip_ink_interval": [document.start, round(document.start + 0.30, 2)],
            "clip_retained_ink": retained, "cases": rows}


def _counts(documents):
    expectations = Counter()
    summaries = {}
    for document in documents:
        expectations.update(row["expected"] for row in document["cases"])
    diagnostics = [
        ("legacy_crop_flags", "crop"),
        ("padded_crop_flags", "crop"),
        ("visual_crop_flags", "crop"),
        ("visual_content_flags", "replacement"),
    ]
    if documents and "wrong_image_anchored" in documents[0]["cases"][0]:
        diagnostics.extend((f"wrong_image_{mode}_flags", "replacement")
                           for mode in ("unanchored", "anchored"))
    for output, positive in diagnostics:
        counts = Counter({"true_flags": 0, "false_flags": 0, "missed_defects": 0,
                          "faithful_false_flags": 0, "wrong_obligation_flags": 0})
        for document in documents:
            for row in document["cases"]:
                expected = row["expected"] == positive
                flagged = "formula" in row[output]
                counts["true_flags"] += expected and flagged
                counts["missed_defects"] += expected and not flagged
                counts["false_flags"] += not expected and flagged
                counts["faithful_false_flags"] += row["expected"] == "faithful" and flagged
                counts["wrong_obligation_flags"] += "distractor" in row[output]
        summaries[output] = dict(counts)
    return {"cases_by_expectation": dict(expectations), "diagnostics": summaries}


def run(font=_FONT, *, wrong_images=False, documents=None):
    if not font.is_file():
        raise ValueError(f"Supply a DejaVu Math TeX Gyre font file: {font}")
    splits = {}
    for split, document in _documents() if documents is None else documents:
        splits.setdefault(split, []).append(_assess(document, font, wrong_images=wrong_images))
    return {"version": 1, "official": False,
            "scope": "Synthetic equation rasters in EPUB spine order",
            "rendering": {"typst": typst.__version__, "pymupdf": pymupdf.VersionBind,
                          "source_math_font": _DEFAULT_MATH, "alternate_math_font": _ALTERNATE_MATH,
                          "alternate_math_font_sha256": sha256(font.read_bytes()).hexdigest()},
            "splits": {split: {**_counts(documents), "documents": documents}
                       for split, documents in splits.items()}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=_FONT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--wrong-images", action="store_true",
                        help="Evaluate opt-in close substitutions and anchored replacements")
    parser.add_argument("--documents", type=Path,
                        help="Read synthetic Document constructor arguments from a JSON list")
    args = parser.parse_args(argv)
    documents = None
    if args.documents is not None:
        documents = [("external", Document(*row)) for row in
                     json.loads(args.documents.read_text(encoding="utf-8"))]
    result = run(args.font, wrong_images=args.wrong_images, documents=documents)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
