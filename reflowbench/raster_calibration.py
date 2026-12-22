"""Compare reviewed source crops with spine rasters independently of EPUB labels."""

from collections import Counter, defaultdict
import io
import re

from .epub import _tag, _value, _visible
from .object_calibration import _caption_contains, _caption_key, _caption_links, _neighbors, _owner
from .semantic_score import Spine, _read

KINDS = ("figure", "display-math")


def _reviewed_bbox(node):
    review = node.get("element_review", {})
    observation = review.get("observation") or {}
    decision = review.get("decision") or {}
    bbox = node.get("bbox")
    if review.get("status") not in {"confirmed", "accepted", "revised", "corrected"}:
        return None
    if not bbox or len(bbox) != 4:
        return None
    x0, y0, x1, y1 = bbox
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1) or (x1 - x0) * (y1 - y0) >= 0.65:
        return None
    override = decision.get("overrides", {})
    if override.get("bbox") == bbox and decision.get("status") == "revised":
        return bbox
    if (observation.get("bbox") == bbox and observation.get("page") == node.get("page")
            and observation.get("status") in {"confirmed", "corrected"}):
        return bbox
    return None


def _references(pdf, nodes, *, keep_pixels=False):
    import pymupdf
    from PIL import Image

    from .visual_match import raster

    refs = []
    with pymupdf.open(pdf) as doc:
        for node in nodes:
            bbox = _reviewed_bbox(node)
            page_number = node.get("page")
            if bbox is None or not isinstance(page_number, int) or not 1 <= page_number <= len(doc):
                continue
            page = doc[page_number - 1]
            rect = page.rect
            x0, y0, x1, y1 = bbox
            clip = pymupdf.Rect(x0 * rect.width, y0 * rect.height, x1 * rect.width, y1 * rect.height)
            embedded = _standalone_image(page, clip, doc) if node["kind"] == "figure" else None
            reference = None
            if embedded:
                try:
                    with Image.open(io.BytesIO(embedded)) as image:
                        reference = raster(image, keep_pixels=keep_pixels)
                except (OSError, ValueError, Image.DecompressionBombError):
                    pass
            if reference is not None:
                basis = "source_image"
            else:
                pixels = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=clip, colorspace=pymupdf.csRGB)
                if pixels.width < 4 or pixels.height < 4:
                    continue
                reference = raster(Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples),
                                   keep_pixels=keep_pixels)
                basis = "rendered_crop"
            refs.append(({"id": node["id"], "kind": node["kind"], "basis": basis}, reference))
    return refs


def _standalone_image(page, clip, doc):
    """Use intrinsic pixels where the reviewed crop is exactly a standalone PDF image."""
    from pymupdf import Rect

    painted = [kind for kind, bbox in page.get_bboxlog()
               if (clip & Rect(bbox)).get_area() > 0.1]
    if painted != ["fill-image"] or page.rotation:
        return None
    for image in page.get_image_info(xrefs=True):
        a, b, c, d, _, _ = image["transform"]
        if (not image["xref"] or a <= 0 or d <= 0 or b or c or
                any(abs(edge - target) > 0.1 for edge, target in zip(image["bbox"], clip))):
            continue
        result = doc.extract_image(image["xref"])
        if result and not result["smask"]:
            return result["image"]
    return None


def _label_claims(epub, graph, images, *, direct_captions=False):
    nodes = {n["id"]: n for n in graph["nodes"]}
    figures = {
        node["id"]: {_caption_key(value) for value in (
            node.get("equivalent", ""), *(nodes[key]["text"] for key in node.get("captions", []))
        ) if value}
        for node in nodes.values() if node["kind"] == "figure"
    }
    equations = defaultdict(set)
    for node in nodes.values():
        if node["kind"] == "display-math" and node.get("label"):
            equations[node["label"].strip("() ")].add(node["id"])
    roots, _ = _read(epub)
    spine = Spine(roots)
    location = {(chapter, index): node for chapter, root in roots.items()
                for index, node in enumerate(_visible(root), 1) if _tag(node) == "img"}
    claims = {}
    for image, _ in images:
        item = location.get((image["chapter"], int(image["image_id"].rsplit(":", 1)[1])))
        if item is None:
            continue
        owner = _owner(item, spine)
        linked = _caption_links(owner, item, spine,
                                [node for node in owner if node in spine.path] if direct_captions else {})
        if not linked:
            if owner is item and (parent := spine.parent[item]) is not None and not _value(parent):
                owner = parent
            linked = {node for node in _neighbors(owner, spine) if _tag(node) in {"p", "figcaption"}}
        labels = [image.get("alt", ""), item.get("aria-label", ""), *(_value(n) for n in linked)]
        keys = {_caption_key(value) for value in labels if value}
        figure_claims = {key for key, expected in figures.items()
                         if any(_caption_contains(label, want) for label in keys for want in expected)}
        equation_claims = set()
        for label in labels:
            match = re.match(r"\s*(?:equation|eq\.)\s*\(([^)]+)\)", label, flags=re.I)
            if match:
                equation_claims.update(equations[match[1].strip()])
        claims[image["image_id"]] = figure_claims | equation_claims
    return claims


def _conservative(row):
    candidate = next((r for r in row["candidates"] if r["image_id"] == row["selected_image_id"]), None)
    return (candidate is not None and candidate["score"] >= 0.86 and
            candidate["difference"] <= 0.08 and candidate["max_tile_difference"] <= 0.35 and
            candidate["aspect_factor"] >= 0.95)


def score(epub_path, graph, pdf_path):
    """Return aggregate raster evidence and compare independently matched labels."""
    from .visual_match import match, spine_images

    nodes = [node for node in graph["nodes"] if node["kind"] in KINDS]
    references = _references(pdf_path, nodes)
    images, issues = spine_images(epub_path)
    claims = _label_claims(epub_path, graph, images) if references and images else {}
    results = match(references, images)
    categories = {}
    for kind in KINDS:
        rows = [row for row in results if row["kind"] == kind]
        counts = Counter(dict.fromkeys((
            "exact_pixels", "unique_similarity", "other_review_candidate", "ambiguous",
            "no_plausible_raster",
        ), 0))
        labels = Counter(dict.fromkeys(("agree", "disagree", "conflicting", "unresolved"), 0))
        for row in rows:
            status = row["status"]
            if status == "review":
                status = "unique_similarity" if _conservative(row) else "other_review_candidate"
            counts[status] += 1
            if status not in {"exact_pixels", "unique_similarity"}:
                continue
            evidence = claims.get(row["selected_image_id"], set())
            if evidence == {row["id"]}:
                labels["agree"] += 1
            elif row["id"] in evidence:
                labels["conflicting"] += 1
            elif evidence:
                labels["disagree"] += 1
            else:
                labels["unresolved"] += 1
        categories[kind] = {
            "obligations": sum(node["kind"] == kind for node in nodes),
            "reviewed_crops": len(rows),
            "standalone_source_images": sum(row["basis"] == "source_image" for row in rows),
            "raster_match": dict(counts),
            "labels_on_matched_rasters": dict(labels),
        }
    return {"version": 1, "spine_rasters": len(images),
            "image_extraction_issues": len(issues), "categories": categories}
