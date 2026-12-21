"""Propose visual reference crops using only pinned JATS and PDFs."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import pymupdf


SCALE = 2
EQUATION = re.compile(r"\((\d+)\)|ð(\d+)Þ")
FIGURE = re.compile(r"Fig\s+(\d+)")
CAPTION = re.compile(r"Fig\s+(\d+)\.(?:\s|$)")


@dataclass
class Line:
    text: str
    box: pymupdf.Rect

    @property
    def middle(self):
        return (self.box.y0 + self.box.y1) / 2


def sha256_file(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def local_name(element):
    return element.tag.rsplit("}", 1)[-1]


def numbered_elements(xml_path):
    for element in ET.parse(xml_path).findall(".//body//*"):
        kind = {"disp-formula": "display-math", "fig": "figure"}.get(local_name(element))
        if kind is None:
            continue
        label = " ".join((element.findtext("label") or "").split())
        yield element, kind, label


def page_lines(page):
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block["lines"]:
            value = "".join(span["text"] for span in line["spans"])
            value = re.sub(r"[\x00-\x1f]", "", value).strip()
            if value:
                yield Line(value, pymupdf.Rect(line["bbox"]))


def anchors(page, lines):
    for line in lines:
        equation = EQUATION.fullmatch(line.text)
        caption = CAPTION.match(line.text)
        if equation and page.rect.width - 40 <= line.box.x1 <= page.rect.width - 32:
            if 65 < line.middle < page.rect.height - 55:
                yield ("display-math", f"({equation[1] or equation[2]})"), line
        if caption and line.box.width > 35:
            yield ("figure", f"Fig {caption[1]}"), line


def equation_box(label, lines, page_rect, images):
    # PLOS uses either full width or a left sidebar. A long text line
    # near the display provides the evidence for the left body margin.
    body = [
        line.box.x0 for line in lines
        if abs(line.middle - label.middle) < 105 and line.box.x1 > 470
        and line.box.width > 230 and len(line.text) > 40
    ]
    if not body:
        return None
    margin = min(body)
    nearby = [
        line for line in lines
        if line is not label and line.box.x1 > margin - 2
        and abs(line.middle - label.middle) <= 10
    ]
    if not nearby or not any(abs(line.middle - label.middle) <= 6 for line in nearby):
        return None
    if any(line.box.x0 < margin + 14 or line.box.x1 > label.box.x0 - 3 for line in nearby):
        return None
    box = pymupdf.Rect(nearby[0].box)
    for line in nearby[1:]:
        box |= line.box
    if box.width < 10 or box.height > 30:
        return None
    # Include a small visual margin. Reject nearby text that could be
    # another display row, prose, or a detached part of the same formula.
    box += (-3, -3, 3, 3)
    guard = pymupdf.Rect(margin - 2, box.y0 - 2, label.box.x0 - 1, box.y1 + 2)
    if any(
        line is not label and line not in nearby and line.box.intersects(guard)
        for line in lines
    ):
        return None
    if any(box.intersects(image) for image in images):
        return None
    if not page_rect.contains(box):
        return None
    return box


def figure_box(label, lines, page_rect, images):
    eligible = [
        box for box in images
        if box.width >= 100 and box.height >= 50 and 0 <= label.box.y0 - box.y1 <= 18
        and abs(box.x0 - label.box.x0) <= 24 and page_rect.contains(box)
    ]
    if len(eligible) != 1:
        return None
    box = eligible[0]
    gap = pymupdf.Rect(box.x0, box.y1, box.x1, label.box.y0)
    if any(line is not label and line.box.intersects(gap) for line in lines):
        return None
    if any(image is not box and image.intersects(box) for image in images):
        return None
    return box


def source_review(element, kind, label):
    if not element.get("id"):
        return "missing_source_id"
    pattern = EQUATION if kind == "display-math" else FIGURE
    if not pattern.fullmatch(label):
        return "missing_or_unsupported_numbered_label"
    tags = {local_name(child) for child in element.iter()}
    if kind == "display-math":
        if "math" not in tags:
            return "missing_mathml"
        for table in (node for node in element.iter() if local_name(node) == "mtable"):
            if sum(local_name(row) in {"mtr", "mlabeledtr"} for row in table) > 1:
                return "multiline_mathml"
    elif sum(local_name(child) == "graphic" for child in element.iter()) != 1:
        return "unsupported_figure_graphic"
    return None


def render_crop(page, box):
    return page.get_pixmap(
        matrix=pymupdf.Matrix(SCALE, SCALE), clip=pymupdf.Rect(box),
        colorspace=pymupdf.csRGB, alpha=False, annots=False,
    )


def crosses_crop_boundary(page, crop):
    # Text extraction boxes can omit parts of tall glyphs. Inspect the
    # same pixel grid as the crop, with context on each side of its edge.
    context = pymupdf.Rect(crop.irect) / SCALE
    context += (-2, -2, 2, 2)
    context = page.get_pixmap(
        matrix=pymupdf.Matrix(SCALE, SCALE), clip=context,
        colorspace=pymupdf.csGRAY, alpha=False, annots=False,
    )
    left = crop.x - context.x
    top = crop.y - context.y
    right = left + crop.width
    bottom = top + crop.height
    pixels = context.samples

    def dark(x, y):
        return (
            0 <= x < context.width and 0 <= y < context.height
            and pixels[y * context.stride + x] < 180
        )

    for x in range(left, right):
        for inner, outer in ((top, top - 1), (bottom - 1, bottom)):
            if dark(x, inner) and any(dark(x + offset, outer) for offset in (-1, 0, 1)):
                return True
    for y in range(top, bottom):
        for inner, outer in ((left, left - 1), (right - 1, right)):
            if dark(inner, y) and any(dark(outer, y + offset) for offset in (-1, 0, 1)):
                return True
    return False


def propose_article(pin, xml_path, pdf_path, output):
    elements = list(numbered_elements(xml_path))
    label_counts = Counter((kind, label) for _, kind, label in elements if label)
    id_counts = Counter(element.get("id") for element, _, _ in elements)
    locations = defaultdict(list)
    proposals, skipped = [], []
    with pymupdf.open(pdf_path) as document:
        for page in document:
            if page.rotation:
                raise ValueError(f"Unsupported rotated page in {pdf_path}")
            lines = list(page_lines(page))
            for key, line in anchors(page, lines):
                locations[key].append((page.number, line, lines))
        for element, kind, label in elements:
            source_id = element.get("id")
            record = {
                "candidate_id": pin["candidate_id"], "source_id": source_id,
                "kind": kind, "label": label,
            }
            reason = source_review(element, kind, label)
            matches = locations[kind, label]
            if not reason and (label_counts[kind, label] != 1 or id_counts[source_id] != 1):
                reason = "duplicate_jats_label_or_id"
            if not reason and len(matches) != 1:
                reason = "ambiguous_pdf_label" if matches else "missing_pdf_label"
            if not reason:
                index, anchor, lines = matches[0]
                page = document[index]
                images = [pymupdf.Rect(info["bbox"]) for info in page.get_image_info()]
                find_box = equation_box if kind == "display-math" else figure_box
                box = find_box(anchor, lines, page.rect, images)
                if box is None:
                    reason = "ambiguous_pdf_geometry"
            if reason:
                skipped.append(dict(record, reason=reason))
                continue
            bbox = [round(coordinate, 3) for coordinate in box]
            pixmap = render_crop(page, bbox)
            if kind == "display-math" and crosses_crop_boundary(page, pixmap):
                skipped.append(dict(record, reason="ink_crosses_equation_crop_boundary"))
                continue
            png = pixmap.tobytes("png")
            digest = sha256(png).hexdigest()
            crop_path = f"crops/{digest}.png"
            (output / crop_path).write_bytes(png)
            proposals.append(dict(
                record, proposal_id=source_id, review_status="unreviewed", page=index + 1,
                bbox_pt=bbox, anchor_bbox_pt=[round(v, 3) for v in anchor.box],
                crop_path=crop_path, sha256=digest, width_px=pixmap.width,
                height_px=pixmap.height,
            ))
    return proposals, skipped


def preview_ids(proposals):
    selected = []
    for kind in ("display-math", "figure"):
        articles = set()
        for proposal in proposals:
            candidate = proposal["candidate_id"]
            if proposal["kind"] != kind or candidate in articles:
                continue
            selected.append(proposal["proposal_id"])
            articles.add(candidate)
            if len(articles) == 6:
                break
    return selected


def build(pins_path, xml_dir, pdf_dir, output):
    pins = json.loads(pins_path.read_text())["drafts"]
    source_pins = []
    inputs = []
    for pin in pins:
        candidate = pin["candidate_id"]
        xml_path = xml_dir / f"{candidate}.xml"
        pdf_path = pdf_dir / f"{candidate}.pdf"
        if sha256_file(xml_path) != pin["jats_sha256"] or sha256_file(pdf_path) != pin["pdf_sha256"]:
            raise ValueError(f"Source pin mismatch for {candidate}")
        source_pins.append({
            key: pin[key] for key in ("candidate_id", "doi", "pdf_sha256", "jats_sha256")
        })
        inputs.append((pin, xml_path, pdf_path))
    output.mkdir(parents=True, exist_ok=True)
    (output / "crops").mkdir(exist_ok=True)
    if (output / "manifest.json").exists():
        raise FileExistsError(f"Manifest already exists in {output}; use a fresh output directory")
    proposals, skipped = [], []
    for pin, xml_path, pdf_path in inputs:
        article_proposals, article_skips = propose_article(pin, xml_path, pdf_path, output)
        proposals.extend(article_proposals)
        skipped.extend(article_skips)
    manifest = {
        "schema_version": 1,
        "source_pins": source_pins,
        "pilot_pins_sha256": sha256_file(pins_path),
        "render": {
            "engine": "PyMuPDF", "version": pymupdf.VersionBind, "scale": SCALE,
            "dpi": 72 * SCALE, "colorspace": "RGB", "alpha": False, "annots": False,
            "format": "png",
        },
        "eligibility": "Numbered body single-row MathML displays and single-image figures with unique JATS IDs, unique PDF labels, and isolated PDF geometry.",
        "limitations": "Pilot-specific heuristics. No inline math, tables, multiline displays, unnumbered displays, vector-only figures, or cross-page crop assembly. Human source review required.",
        "proposals": proposals,
        "skipped": skipped,
        "preview_ids": preview_ids(proposals),
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pins", type=Path, default=Path("docs/source-draft-pilot.json"))
    parser.add_argument("--xml-dir", type=Path, default=Path("work/xml"))
    parser.add_argument("--pdf-dir", type=Path, default=Path("work/pdfs"))
    parser.add_argument("--output", type=Path, default=Path("work/source"))
    args = parser.parse_args()
    manifest = build(args.pins, args.xml_dir, args.pdf_dir, args.output)
    print(f"{len(manifest['proposals'])} proposals, {len(manifest['skipped'])} skips")
    print(f"{len(manifest['preview_ids'])} preview IDs in {args.output / 'manifest.json'}")


if __name__ == "__main__":
    main()
