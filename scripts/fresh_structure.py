"""Diagnose table structure and raster figures in archived fresh25 outputs."""

import argparse
from collections import Counter, defaultdict
import io
import json
from pathlib import Path
from xml.etree import ElementTree as ET
import re
import unicodedata
from zipfile import BadZipFile

import pymupdf
from PIL import Image

from reflowbench.epub import _label, _row_cells, _text
from reflowbench import structure_check, visual_match
from scripts import jats_structure, visual_sources
from scripts.fresh25_sources import selection_rows
from scripts.matrix_run import artifact, ledger
from scripts.prospective20 import LINE_HYPHEN, canonical
from scripts.reviewed_comparison import digest, read_json, require, write_new
from scripts.semantic_pilot import bind_output


LIMITATIONS = {
    "source_scope": "JATS tables and figures in article bodies. Other sources and JATS material outside the body are uncovered.",
    "table_source": "A unique caption prefix and exact distinct row text below it on the same page attest a table. Remaining markup comes from JATS.",
    "table_output": "Spine DOM structure and exact source row witnesses. Repeated rows do not count as selectable text witnesses. CSS, rendering, and images of tables are outside scope.",
    "table_fields": "Numeric token differences compare aligned cells returned by the structure checker. Missing or shifted rows and cells can cause positional differences. Caption coverage is reported separately.",
    "figure_source": "A unique PDF caption prefix and one nearby, isolated embedded raster. Multi-graphic, vector, remote, and uncertain crops are uncovered.",
    "figure_output": "Standalone spine raster occurrences only. Exact rendered pixels or exact decoded embedded rasters with guarded PDF appearance can verify pixels. Similarity requires review. Captions, placement and visual omission are outside scope.",
}
TABLE_CHECKS = {
    "table_row_count", "table_row_group", "table_cell_count", "table_cell", "table_headers",
    "table_nesting", "nested_table_cell",
}
NUMBER = re.compile(r"[+\-−]?(?:[0-9]+(?:[.,][0-9]+)*|[.,][0-9]+)(?:[eE][+\-−]?[0-9]+)?%?")
FIGURE_LABEL = re.compile(r"fig(?:ure)?\.?\s*(\d+[a-z]?)\s*[.:]?", re.I)


def words(text):
    text = LINE_HYPHEN.sub("", text.replace("\u00ad", ""))
    return re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())


def caption_key(label, caption):
    key = words(label)
    content = words(caption)[:5]
    if not key or not content:
        return ()
    if key[0] == "figure":
        key[0] = "fig"
    return tuple(key + content)


def caption_locations(pages, keys):
    """Find caption prefixes at extracted line starts, allowing line wraps."""
    locations = defaultdict(list)
    lengths = {len(key) for key in keys}
    for index, lines in enumerate(pages):
        for offset, line in enumerate(lines):
            head = words(line.text)
            if not head:
                continue
            if head[0] == "figure":
                head[0] = "fig"
            continuation = [other.text for other in lines[offset + 1:offset + 3]
                            if abs(other.box.x0 - line.box.x0) < 24
                            and 0 <= other.box.y0 - line.box.y0 < 42]
            joined = words(" ".join([line.text, *continuation]))
            if joined and joined[0] == "figure":
                joined[0] = "fig"
            for length in lengths:
                key = tuple(joined[:length])
                if key in keys:
                    locations[key].append((index, line))
    return locations


def row_key(row):
    return _label(" ".join(cell["text"] for cell in row["cells"]))


def searchable(text):
    # Keep spaces and punctuation so numeric rows cannot match inside a token.
    normalized = unicodedata.normalize("NFKC", LINE_HYPHEN.sub("", text.replace("\u00ad", "")))
    return " " + _label(normalized) + " "


def row_witnesses(rows, witnesses, *, unique=False):
    keys = Counter(searchable(row_key(row)).strip() for row in rows)
    observed = 0
    for key, count in keys.items():
        if count != 1 or len(canonical(key)) < 8 or len(key.split()) < 2:
            continue
        pattern = re.compile(r"(?<= )" + re.escape(key) + r"(?= )")
        observed += any(len(pattern.findall(text)) == 1 if unique else pattern.search(text) is not None
                        for text in witnesses)
    return observed


def table_source(source, wrapper, locations, table_anchors, document):
    key = caption_key(wrapper["label"], wrapper["caption"]) if wrapper else ()
    matches = locations.get(key, [])
    if len(matches) != 1:
        return {"status": "uncovered", "reason": "no_unique_pdf_caption"}
    index, caption = matches[0]
    page = document[index]
    bottom = min((anchor.box.y0 for anchor in table_anchors[index]
                  if anchor.box.y0 > caption.box.y1), default=page.rect.y1)
    region = pymupdf.Rect(page.rect.x0, caption.box.y1, page.rect.x1, bottom)
    texts = [searchable(page.get_text(clip=region, sort=sort)) for sort in (False, True)]
    observed = row_witnesses(source["rows"], texts, unique=True)
    needed = min(2, len(source["rows"]))
    if not needed or observed < needed:
        return {"status": "uncovered", "reason": "insufficient_pdf_row_witnesses",
                "caption_page": index + 1, "pdf_row_witnesses": observed}
    return {"status": "pdf_attested", "caption_page": index + 1, "pdf_row_witnesses": observed}


def centered_box(anchor, lines, page_rect, images):
    box = visual_sources.figure_box(anchor, lines, page_rect, images)
    if box is None:
        eligible = [
            image for image in images
            if image.width >= 90 and image.height >= 45
            and 0 <= anchor.box.y0 - image.y1 <= 20
            and image.x0 <= anchor.box.x1 and anchor.box.x0 <= image.x1
            and page_rect.contains(image)
        ]
        if len(eligible) != 1:
            return None
        box = eligible[0]
    guard = pymupdf.Rect(box.x0, box.y0, box.x1, anchor.box.y0)
    if any(line is not anchor and line.box.intersects(guard) for line in lines):
        return None
    if any(image is not box and image.intersects(box) for image in images):
        return None
    return box



def guarded_embedded_raster(page, box, image_occurrences, rendered):
    """Decode a single embedded image whose guarded page appearance agrees."""
    matched = [entry for entry in image_occurrences if pymupdf.Rect(entry["bbox"]) == box]
    if len(matched) != 1:
        return None
    occurrence = matched[0]
    a, b, c, d, _, _ = occurrence["transform"]
    xref = occurrence.get("xref")
    if not xref or min(a, d) <= 0 or abs(b) > 0.001 or abs(c) > 0.001:
        return None
    for key in ("Mask", "SMask", "ImageMask", "Decode"):
        if page.parent.xref_get_key(xref, key) not in {("null", "null"), ("bool", "false")}:
            return None

    paint = page.get_bboxlog()
    image_paint = [index for index, (kind, bounds) in enumerate(paint) if kind == "fill-image"
                   and max(abs(value - target) for value, target in zip(bounds, box, strict=True)) < 0.02]
    if len(image_paint) != 1 or any(
        kind != "ignore-text" and pymupdf.Rect(bounds).intersects(box)
        for kind, bounds in paint[image_paint[0] + 1:]
    ):
        return None
    embedded = page.parent.extract_image(xref)
    if not embedded or embedded.get("smask"):
        return None
    try:
        with Image.open(io.BytesIO(embedded["image"])) as image:
            if getattr(image, "is_animated", False) or image.mode not in {"RGB", "L"}:
                return None
            original = visual_match.raster(image)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    appearance = visual_match._comparison(rendered, original)
    if (appearance is None or appearance["difference"] > 0.06
            or appearance["max_tile_difference"] > 0.35 or appearance["aspect_factor"] < 0.96):
        return None
    return original

def figure_source(source, element, locations, lines, document, image_boxes):
    if not FIGURE_LABEL.fullmatch(source["label"]):
        return {"status": "uncovered", "reason": "unsupported_numbered_label"}, None, None
    if sum(visual_sources.local_name(node) == "graphic" for node in element.iter()) != 1:
        return {"status": "uncovered", "reason": "unsupported_graphic_count"}, None, None
    matches = locations.get(caption_key(source["label"], source["caption"]), [])
    if len(matches) != 1:
        return {"status": "uncovered", "reason": "no_unique_pdf_caption"}, None, None
    index, anchor = matches[0]
    page = document[index]
    if index not in image_boxes:
        image_boxes[index] = page.get_image_info(xrefs=True)
    occurrences = image_boxes[index]
    boxes = [pymupdf.Rect(image["bbox"]) for image in occurrences]
    box = None if page.rotation else centered_box(anchor, lines[index], page.rect, boxes)
    if box is None:
        return {"status": "uncovered", "reason": "no_unique_isolated_above_caption_raster",
                "caption_page": index + 1}, None, None
    bounds = [round(value, 3) for value in box]
    pixmap = visual_sources.render_crop(page, bounds)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    rendered = visual_match.raster(image)
    original = guarded_embedded_raster(page, box, occurrences, rendered)
    return {"status": "pdf_crop_proposed", "caption_page": index + 1, "bbox_pt": bounds,
            "guarded_embedded_raster": original is not None}, rendered, original


def article_sources(data, pdf):
    structure = jats_structure.structure(data)
    wrappers = {item["node"]: item for item in structure["tables"] if item["tag"] == "table-wrap"}
    source_tables = [item for item in structure["tables"] if item["tag"] == "table"]
    tables_at_wrapper = Counter(item["wrapper"] for item in source_tables)
    root = ET.fromstring(data)
    figures = list(root.find("body").iter("fig"))
    source = {"tables": [], "figures": []}
    if not source_tables and not figures:
        return structure, source, []
    keys = Counter(caption_key(item["label"], item["caption"])
                   for item in [*wrappers.values(), *structure["figures"]])
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        lines = [list(visual_sources.page_lines(page)) for page in document]
        locations = caption_locations(lines, {key for key, count in keys.items() if key and count == 1})
        table_anchors = defaultdict(list)
        for wrapper in wrappers.values():
            for index, anchor in locations.get(caption_key(wrapper["label"], wrapper["caption"]), []):
                table_anchors[index].append(anchor)
        for table in source_tables:
            wrapper = wrappers.get(table["wrapper"]) if tables_at_wrapper[table["wrapper"]] == 1 else None
            record = table_source(table, wrapper, locations, table_anchors, document)
            source["tables"].append({"node": table["node"], "rows": len(table["rows"]),
                                     "cells": sum(len(row["cells"]) for row in table["rows"]), **record})
        raster_references = []
        image_boxes = {}
        for figure, element in zip(structure["figures"], figures, strict=True):
            record, raster, original = figure_source(figure, element, locations, lines, document, image_boxes)
            source["figures"].append({"node": figure["node"], **record})
            if raster is not None:
                raster_references.append(({"node": figure["node"]}, raster, original))
    return structure, source, raster_references


def check_tables(epub, structure, sources):
    if not any(source["status"] == "pdf_attested" for source in sources):
        return {}
    comparison = structure_check.evaluate(epub, {**structure, "sections": [], "figures": []})
    by_source = defaultdict(list)
    native_tables = 0
    for detail in comparison["details"]:
        key = detail["check"]
        if key == "epub":
            return {source["node"]: {"status": "unreadable_spine"} for source in sources
                    if source["status"] == "pdf_attested"}
        if key == "unmapped_epub" and detail["tag"] == "table":
            native_tables += detail["count"]
        if key == "mapping" and detail["status"] == "pass":
            native_tables += 1
        if "source" in detail:
            by_source[detail["source"]].append(detail)

    positions, _, candidates, _, _ = structure_check._index(epub, lambda *args, **kwargs: None,
                                                          hash_images=False)
    native = {positions[node]: node for node in candidates["table"]}
    text = [searchable("".join(_text(body))) for _, body, _, _ in structure_check._read(epub)]
    tables = {item["node"]: item for item in structure["tables"] if item["tag"] == "table"}
    results = {}
    for source in sources:
        if source["status"] != "pdf_attested":
            continue
        node = source["node"]
        checks = by_source[node]
        checks_by_state = {state: Counter(row["check"] for row in checks
                                         if row["check"] in TABLE_CHECKS and row["status"] == state)
                           for state in ("pass", "fail", "review")}
        wrapper = tables[node]["wrapper"]
        caption = next((row["status"] for row in by_source[wrapper]
                        if row["check"] == "table_caption"), None)
        mapped = next((check["spine_node"] for check in checks
                       if check["check"] == "mapping" and check["status"] == "pass"), None)
        native_rows = []
        if mapped is not None:
            native_rows = [
                searchable(" ".join(_label("".join(_text(cell, skip_tables=True))) for cell in row))
                for row in _row_cells(native[mapped])
            ]
        witness_count = row_witnesses(tables[node]["rows"], native_rows)
        exact_rows = (mapped is not None and checks_by_state["pass"]["table_cell"]
                      + checks_by_state["fail"]["table_cell"] > 0
                      and not checks_by_state["fail"].keys() & {"table_row_count", "table_cell_count"}
                      and all(check["expected"]["text"] == check["actual"]["text"] for check in checks
                              if check["check"] == "table_cell" and check["status"] == "fail"))
        trusted_mapping = mapped is not None and (caption == "pass" or witness_count >= 2 or exact_rows)
        if trusted_mapping:
            verdict = ("native_structure_mismatch" if checks_by_state["fail"]
                       else "native_structure_review" if checks_by_state["review"]
                       else "native_structure_match")
        else:
            verdict = "no_native_table" if not native_tables else "unresolved_native_mapping"
        results[node] = {"status": verdict,
                         "selectable_row_witnesses": row_witnesses(tables[node]["rows"], text)}
        if trusted_mapping:
            cell_changes = Counter()
            for check in checks:
                if check["check"] == "table_cell" and check["status"] == "fail":
                    expected, actual = check["expected"], check["actual"]
                    cell_changes.update(field for field in ("text", "tag", "colspan", "rowspan", "scope")
                                        if expected[field] != actual[field])
                    if expected["text"] != actual["text"]:
                        expected_numbers = NUMBER.findall(expected["text"])
                        actual_numbers = NUMBER.findall(actual["text"])
                        if expected_numbers != actual_numbers:
                            cell_changes["numeric_token_sequence"] += 1
            results[node].update(native_caption=caption, native_checks=checks_by_state,
                                 native_cell_changes=cell_changes, native_row_witnesses=witness_count)
    return results


def check_figures(epub, references):
    if not references:
        return {}, {}
    try:
        images, issues = visual_match.spine_images(epub)
    except (BadZipFile, ET.ParseError, KeyError, OSError, ValueError, TypeError):
        return {record["node"]: {"status": "unreadable_spine"} for record, _, _ in references}, {}
    results = {}
    embedded = {record["node"]: (raster.size, raster.digest) for record, _, raster in references
                if raster is not None}
    claim_counts = Counter(embedded.values())
    image_ids = defaultdict(list)
    for record, image in images:
        image_ids[(image.size, image.digest)].append(record["image_id"])
    rendered = [(record, image) for record, image, _ in references]
    for match in visual_match.match(rendered, images):
        results[match["node"]] = {key: match[key] for key in
                                  ("status", "reason", "selected_image_id", "plausible_count")}
        if match["selected_image_id"]:
            results[match["node"]].update({key: match["candidates"][0][key] for key in
                                           ("score", "difference", "max_tile_difference", "aspect_factor")})
        if match["node"] in embedded:
            key = embedded[match["node"]]
            exact_ids = image_ids[key]
            result = results[match["node"]]
            result["embedded_exact_occurrences"] = len(exact_ids)
            if claim_counts[key] == 1 and len(exact_ids) == 1:
                if match["selected_image_id"] in {None, exact_ids[0]}:
                    result.update(status="exact_embedded_raster",
                                  reason="unique_guarded_embedded_pixels",
                                  rendered_status=match["status"],
                                  selected_image_id=exact_ids[0])
                else:
                    result["embedded_conflicts_with_rendered_candidate"] = True
    return results, {"readable_raster_occurrences": len(images),
                     "raster_extraction_issues": dict(Counter(issue["reason"] for issue in issues))}


def summarize(documents, tools):
    inventory = Counter()
    estimates = {"tables": Counter(), "figures": Counter()}
    outcomes = {tool: {axis: Counter() for axis in estimates} for tool in tools}
    cell_changes = {tool: Counter() for tool in tools}
    for document in documents:
        inventory.update(document["source_inventory"])
        for axis, records in document["sources"].items():
            estimates[axis].update(record["status"] for record in records)
            for tool, output in document["tools"].items():
                if output["status"] in {"returned", "empty"}:
                    outcomes[tool][axis].update(item["status"] for item in output[axis].values())
                else:
                    count = sum(record["status"] != "uncovered" for record in records)
                    if count:
                        outcomes[tool][axis][output["status"]] += count
                if axis == "tables":
                    for result in output[axis].values():
                        cell_changes[tool].update(result.get("native_cell_changes", {}))
    guarded = sum(figure.get("guarded_embedded_raster", False)
                  for document in documents for figure in document["sources"]["figures"])
    return {"source_inventory": inventory, "source_coverage": estimates,
            "guarded_embedded_figure_references": guarded, "tool_outcomes": outcomes,
            "native_cell_changes": cell_changes}


def assess(selection, lock, archive, root, runs):
    selection_hash = digest(selection.read_bytes())
    lock_hash = digest(lock.read_bytes())
    rows = selection_rows(selection)
    archive_bytes = archive.read_bytes()
    published = read_json(archive_bytes)
    frozen = read_json(lock.read_bytes())
    require(published["selection_sha256"] == frozen["selection_sha256"] == selection_hash
            and published["reference_lock_sha256"] == lock_hash, "Archive input pins differ")
    archived = {row["id"]: row for row in published["documents"]}
    ids = {row["id"] for row in rows}
    require(len(archived) == len(published["documents"]) and ids == archived.keys()
            and ids == frozen["documents"].keys(), "Archive document inventory differs")

    tools = published["tools"]
    require({tool: pin["version"] for tool, pin in tools.items()} == frozen["converter_versions"],
            "Archive converter versions differ")
    records = [{"id": row["id"], "sha256": {"pdf": row["pdf_sha256"]}} for row in rows]
    ledgers = {}
    for tool in tools:
        provenance, ledgers[tool] = ledger(runs / tool, tool, records)
        require(provenance == tools[tool], f"Archived ledger differs for {tool}")
    documents = []
    for row in rows:
        identifier = row["id"]
        pdf = (root / "pdfs" / f"{identifier}.pdf").read_bytes()
        data = (root / "sources" / f"{identifier}.{row['source_suffix']}").read_bytes()
        pin = frozen["documents"][identifier]
        require(digest(pdf) == row["pdf_sha256"] == pin["pdf_sha256"]
                and digest(data) == row["source_sha256"] == pin["source_sha256"],
                f"Archived inputs differ for {identifier}")
        inventory = {}
        for axis in ("tables", "figures"):
            count = pin["evidence"].get(f"source_{axis}")
            if count is not None:
                inventory[f"{row['source_kind']}_{axis}"] = count
        source = {"tables": [], "figures": []}
        source_scope = "outside_source_scope"
        references = []
        if row["source_kind"] == "jats":
            source_scope = "jats_article_body"
            root_element = ET.fromstring(data)
            for axis, tag in (("tables", "table"), ("figures", "fig")):
                outside_body = sum(1 for _ in root_element.iter(tag)) - inventory[f"jats_{axis}"]
                if outside_body:
                    inventory[f"outside_jats_body_{axis}"] = outside_body
            structure, source, references = article_sources(data, pdf)
            for axis in source:
                require(len(source[axis]) == inventory[f"jats_{axis}"],
                        f"JATS {axis} inventory differs for {identifier}")

        results = {}
        for tool in tools:
            folder = runs / tool
            actual, _ = artifact(folder, identifier, ledgers[tool][identifier])
            require(actual == archived[identifier]["tools"][tool]["artifact"],
                    f"Archived artifact differs for {tool}/{identifier}")
            output = {"status": actual["status"], "tables": {}, "figures": {}}
            if actual["status"] in {"returned", "empty"}:
                epub, _ = bind_output(folder, identifier, actual)
                if source["tables"]:
                    output["tables"] = check_tables(epub, structure, source["tables"])
                if references:
                    output["figures"], output["raster_inventory"] = check_figures(epub, references)
                bind_output(folder, identifier, actual)
            results[tool] = output
        documents.append({"id": identifier, "source_kind": row["source_kind"],
                          "source_scope": source_scope, "source_inventory": inventory,
                          "sources": source, "tools": results})
    for tool in tools:
        require(digest((runs / tool / "run.jsonl").read_bytes()) == tools[tool]["ledger_sha256"],
                f"Ledger changed during assessment for {tool}")
    return {
        "version": 1, "official": False, "scope": "exploratory fresh25 structure diagnostic",
        "selection_sha256": selection_hash, "reference_lock_sha256": lock_hash,
        "archive_sha256": digest(archive_bytes), "archive_tools": tools,
        "diagnostic_sha256": digest(Path(__file__).read_bytes()),
        "pdf_library_version": pymupdf.__version__,
        "limitations": LIMITATIONS, "aggregate": summarize(documents, tools), "documents": documents,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", default=Path("docs/fresh25-selection.json"), type=Path)
    parser.add_argument("--lock", default=Path("docs/fresh25-lock.json"), type=Path)
    parser.add_argument("--archive", default=Path("docs/fresh25.json"), type=Path)
    for name in ("sources", "runs", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)
    report = assess(args.selection, args.lock, args.archive, args.sources, args.runs)
    write_new(args.output, report)
    print(json.dumps(report["aggregate"], indent=2))


if __name__ == "__main__":
    main()
