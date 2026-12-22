"""Compare hash-pinned fresh25 book HTML tables and PDF rasters with archived EPUBs."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
from zipfile import BadZipFile

from PIL import Image
import pymupdf

from reflowbench import structure_check, visual_match
from reflowbench.epub import _BLOCK, _SKIP, _label, _tag, _text, _visible
from scripts import fresh_structure, visual_sources
from scripts.fresh25_sources import selection_rows
from scripts.matrix_run import artifact, ledger
from scripts.reviewed_comparison import digest, read_json, require, write_new
from scripts.semantic_pilot import bind_output


VOID = set("area base br col embed hr img input link meta param source track wbr".split())
IGNORED_WITNESS_TEXT = _SKIP | {"caption", "figure", "figcaption", "h1", "h2", "h3", "h4", "h5", "h6"}
GROUPS = {"thead", "tbody", "tfoot"}
NUMERIC_NON_TEXT = {"svg", "math", "img", "object", "embed", "table"}
NUMERIC_GENERATED_STYLE = re.compile(r"counter-(?:increment|reset|set)\s*:|display\s*:\s*list-item\b", re.I)
FIGURE_CAPTION = re.compile(r"(Fig(?:ure)?\.?\s+\d+(?:\.\d+)*[a-z]?)[.:]?\s+(.+)", re.I)
LIMITATIONS = {
    "scope": "Exploratory diagnosis of four HTML companion editions. Markup includes examples and layout tables. The inventory of figure tags does not enumerate all illustrations.",
    "table_reference": "One PDF page must contain two distinct full-row witnesses or one full row for a single-row table. At least one witness must come from a multi-cell data row. Witnesses are unique in the HTML row inventory and in each applicable PDF extraction order. Edition changes, wrapping, and multi-page tables can reduce coverage.",
    "table_mapping": "Unique reciprocal matching requires sufficient row witnesses inside native table rows. Captions and headings cannot establish a mapping. Unresolved native mapping can include partially preserved, altered, or unrelated native tables.",
    "table_comparison": "Checks row order, row groups, and row and cell counts. Cell fields are compared only in equal-width rows aligned by complete text or unique unchanged leading cell. Nested tables are flagged for review. Image cells, explicit headers/ID associations, appearance, and CSS behavior are outside scope.",
    "numeric_comparison": "Compares literal numeric token sequences in aligned cells. Cells containing list markup or inline marker or counter styles are unassessed because DOM text omits generated numbering. Cells with image, math, or nested-table content are also unassessed for numeric tokens. These flags are separate from raw text and structure differences.",
    "selectable_text": "Full-row witnesses in DOM text with headings, captions and figures excluded. A witness can occur in flattened or table text and does not establish table semantics.",
    "figure_reference": "The HTML provides a caption and remote image metadata. A uniquely captioned, proportionally consistent, isolated PDF raster supplies pixel evidence. The remote HTML assets were not fetched.",
    "figure_comparison": "Standalone EPUB raster occurrences only. Exact pixel evidence applies to the PDF raster. Similarity requires review. Placement, accessibility, captions, and other illustrations remain unassessed.",
}


class BookHTML(HTMLParser):
    """Collect a DOM for the explicit markup in the archived UTF-8 books."""

    def __init__(self):
        super().__init__()
        self.root = ET.Element("document")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = ET.SubElement(self.stack[-1], tag, {key: value or "" for key, value in attrs})
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.stack.pop()

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        parent = self.stack[-1]
        if len(parent):
            child = parent[-1]
            child.tail = (child.tail or "") + data
        else:
            parent.text = (parent.text or "") + data


@dataclass(frozen=True)
class Cell:
    tag: str
    text: str
    colspan: str
    rowspan: str
    scope: str
    witness: str
    numeric_flags: frozenset[str]


def span(node, field):
    value = node.get(field, "1").strip()
    return str(int(value)) if re.fullmatch(r"[0-9]{1,5}", value) else value


def selectable_text(node):
    if _tag(node) in IGNORED_WITNESS_TEXT or "hidden" in node.attrib:
        return ""
    if _tag(node) in {"br", "hr"}:
        return " "
    parts = [node.text or ""]
    for child in node:
        parts.extend((selectable_text(child), child.tail or ""))
    text = "".join(parts)
    return f" {text} " if _tag(node) in _BLOCK else text


def numeric_flags(node):
    tag = _tag(node)
    if "hidden" in node.attrib or tag in _SKIP - {"svg"}:
        return frozenset()
    if tag in NUMERIC_NON_TEXT:
        return frozenset({"unsupported_cell_content"})
    flags = set().union(*(numeric_flags(child) for child in node))
    if tag in {"ol", "ul", "li"} or NUMERIC_GENERATED_STYLE.search(node.get("style", "")):
        flags.add("possible_generated_list_numbering")
    return frozenset(flags)


def rows(table, group="tbody"):
    for node in table:
        tag = _tag(node)
        if "hidden" in node.attrib:
            continue
        if tag in GROUPS:
            yield from rows(node, tag)
        elif tag == "tr":
            yield group, tuple(
                Cell(_tag(cell), _label("".join(_text(cell, skip_tables=True))), span(cell, "colspan"),
                     span(cell, "rowspan"), cell.get("scope", "").strip().lower(),
                     _label(selectable_text(cell)) if not any(_tag(child) == "table" for child in cell.iter())
                     else "", numeric_flags(cell))
                for cell in node if _tag(cell) in {"th", "td"} and "hidden" not in cell.attrib
            )


def row_key(row):
    return fresh_structure.searchable(" ".join(cell.witness for cell in row)).strip()


def source_keys(tables):
    frequency = Counter(row_key(cells) for table in tables for _, cells in table)
    records = []
    for table in tables:
        keys = {}
        for index, (_, cells) in enumerate(table, 1):
            key = row_key(cells)
            if frequency[key] != 1 or sum(char.isalnum() for char in key) < 8 or len(key.split()) < 2:
                continue
            populated = sum(bool(cell.witness) for cell in cells)
            keys[index] = (key, populated, populated >= 2 and any(cell.tag == "td" and cell.witness for cell in cells))
        records.append(keys)
    return records


def witnesses_suffice(witnesses, keys, row_count):
    return len(witnesses) >= min(2, row_count) and any(keys[index][2] for index in witnesses)


def pdf_witnesses(document, all_keys):
    """Return page numbers for row keys seen exactly once in each PDF text order that finds them."""
    pages = [[] for _ in (False, True)]
    for page in document:
        for index, sort in enumerate((False, True)):
            pages[index].append(fresh_structure.searchable(page.get_text(sort=sort)))
    hits = {}
    for key in sorted({entry[0] for keys in all_keys for entry in keys.values()}):
        pattern = re.compile(r"(?<= )" + re.escape(key) + r"(?= )")
        by_order = [{index: count for index, text in enumerate(order, 1)
                     if (count := len(pattern.findall(text)))} for order in pages]
        possible = {page for order in by_order for page in order}
        if len(possible) == 1 and all(sum(order.values()) <= 1 for order in by_order):
            hits[key] = possible.pop()
    return hits


def corroborate(table, keys, pdf_hits):
    by_page = defaultdict(list)
    for index, (key, _, _) in keys.items():
        if key in pdf_hits:
            by_page[pdf_hits[key]].append(index)
    supported = [(page, indices) for page, indices in sorted(by_page.items())
                 if witnesses_suffice(indices, keys, len(table))]
    evidence = [{"page": page, "rows": indices} for page, indices in sorted(by_page.items())]
    if len(supported) == 1:
        return {"status": "pdf_attested", "attestation_page": supported[0][0], "row_witnesses": evidence}
    reason = "multiple_supported_pdf_pages" if supported else "insufficient_unique_pdf_rows"
    return {"status": "uncovered", "reason": reason, "row_witnesses": evidence}


def table_inventory(tables):
    return {"tables": len(tables), "rows": sum(map(len, tables)),
            "cells": sum(len(cells) for table in tables for _, cells in table)}


def align_rows(source, actual):
    def text(row):
        return tuple(cell.text for cell in row[1])

    source_text = [text(row) for row in source]
    actual_text = [text(row) for row in actual]
    if source_text == actual_text:
        return dict(enumerate(range(len(source))))
    aligned = {}
    for keys in (
        (source_text, actual_text),
        ([row[0] if row else "" for row in source_text], [row[0] if row else "" for row in actual_text]),
    ):
        left, right = keys
        left_counts, right_counts = Counter(left), Counter(right)
        right_positions = {key: index for index, key in enumerate(right) if key and right_counts[key] == 1}
        claimed = set(aligned.values())
        for index, key in enumerate(left):
            target = right_positions.get(key)
            if left_counts[key] == 1 and target is not None and target not in claimed and index not in aligned:
                aligned[index] = target
    return aligned


def structure_changes(source, actual):
    aligned = align_rows(source, actual)
    compared_cells = 0
    changes = Counter()
    numeric = {"compared_cells": 0, "unassessed_cells": 0, "unassessed_reasons": Counter()}
    if len(source) != len(actual):
        changes["row_count"] += 1
    if [aligned[index] for index in sorted(aligned)] != sorted(aligned.values()):
        changes["row_order"] += 1
    for left_index, right_index in aligned.items():
        group, cells = source[left_index]
        target_group, target_cells = actual[right_index]
        if group != target_group:
            changes["row_group"] += 1
        if len(cells) != len(target_cells):
            changes["cell_count"] += 1
            continue
        compared_cells += len(cells)
        for left, right in zip(cells, target_cells, strict=True):
            for field in ("text", "tag", "colspan", "rowspan", "scope"):
                if getattr(left, field) != getattr(right, field):
                    changes[field] += 1
            flags = left.numeric_flags | right.numeric_flags
            if flags:
                numeric["unassessed_cells"] += 1
                numeric["unassessed_reasons"].update(flags)
            else:
                numeric["compared_cells"] += 1
                if fresh_structure.NUMBER.findall(left.text) != fresh_structure.NUMBER.findall(right.text):
                    changes["numeric_token_sequence"] += 1
    return changes, {"aligned_rows": len(aligned), "compared_cells": compared_cells,
                     "unaligned_source_rows": len(source) - len(aligned),
                     "unaligned_native_rows": len(actual) - len(aligned),
                     "uncompared_source_cells": sum(len(cells) for _, cells in source) - compared_cells,
                     "uncompared_native_cells": sum(len(cells) for _, cells in actual) - compared_cells}, numeric


def has_nested(node):
    return sum(_tag(child) == "table" for child in _visible(node)) > 1


def check_tables(epub, elements, source_tables, sources, all_keys):
    try:
        bodies = [body for _, body, _, _ in structure_check._read(epub)]
    except (BadZipFile, ET.ParseError, KeyError, OSError, ValueError, TypeError):
        return {"tables": {source["id"]: {"status": "unreadable_spine"} for source in sources
                           if source["status"] == "pdf_attested"}}
    native = [node for body in bodies for node in _visible(body) if _tag(node) == "table"]
    actual_tables = [list(rows(node)) for node in native]
    output_rows = [defaultdict(list) for _ in native]
    for table, index in zip(actual_tables, output_rows, strict=True):
        for _, cells in table:
            index[row_key(cells)].append(sum(bool(cell.witness) for cell in cells))
    matches, claims = defaultdict(dict), Counter()
    for index, (table, keys) in enumerate(zip(source_tables, all_keys, strict=True)):
        for candidate, actual in enumerate(output_rows):
            witnessed = [row for row, (key, populated, _) in keys.items()
                         if len(actual.get(key, ())) == 1 and actual[key][0] >= min(2, populated)]
            if witnesses_suffice(witnessed, keys, len(table)):
                matches[index][candidate] = witnessed
                claims[candidate] += 1

    text = [fresh_structure.searchable(selectable_text(body)) for body in bodies]
    results = {}
    for index, (source, keys) in enumerate(zip(sources, all_keys, strict=True)):
        if source["status"] != "pdf_attested":
            continue
        candidate = next(iter(matches[index])) if len(matches[index]) == 1 else None
        result = {"status": "unresolved_native_mapping" if native else "no_native_table",
                  "native_candidate_count": len(matches[index]),
                  "selectable_rows": [row for row, (key, _, _) in keys.items()
                                      if any(f" {key} " in chapter for chapter in text)]}
        if candidate is not None and claims[candidate] == 1:
            changes, alignment, numeric = structure_changes(source_tables[index], actual_tables[candidate])
            nested = has_nested(elements[index]) or has_nested(native[candidate])
            incomplete = nested or alignment["unaligned_source_rows"] or alignment["unaligned_native_rows"]
            shape_changes = changes.keys() - {"text", "numeric_token_sequence"}
            content_changes = changes.keys() & {"text", "row_count", "row_order", "cell_count"}
            result.update(status=("native_structure_mismatch" if changes else
                                  "native_structure_review" if incomplete else "native_structure_match"),
                          native_table=candidate + 1, native_witness_rows=matches[index][candidate],
                          compared_native_inventory=table_inventory([actual_tables[candidate]]),
                          changes=changes, nested_markup=nested, alignment=alignment, numeric_comparison=numeric,
                          shape_matches=False if shape_changes else None if incomplete else True,
                          cell_text_matches=False if content_changes else None if incomplete else True)
        results[source["id"]] = result
    return {"native_inventory": table_inventory(actual_tables), "tables": results}


def figure_references(document, figures):
    captions = []
    for figure in figures:
        node = next((child for child in figure if _tag(child) == "figcaption"), None)
        caption = FIGURE_CAPTION.fullmatch(_label("".join(_text(node)))) if node is not None else None
        captions.append(fresh_structure.caption_key(*caption.groups()) if caption else ())
    frequency = Counter(captions)
    lines = [list(visual_sources.page_lines(page)) for page in document] if figures else []
    locations = fresh_structure.caption_locations(lines, {key for key, count in frequency.items()
                                                         if key and count == 1})
    records, references = [], []
    for ordinal, (figure, key) in enumerate(zip(figures, captions, strict=True), 1):
        record = {"node": f"figure-{ordinal}", "status": "uncovered"}
        records.append(record)
        images = [node for node in _visible(figure) if _tag(node) == "img"]
        record["html_images"] = len(images)
        record["html_remote_images"] = sum(bool(urlsplit(node.get("src", "")).netloc) for node in images)
        matches = locations.get(key, ())
        if len(matches) != 1 or len(images) != 1:
            record["reason"] = "no_unique_pdf_caption_or_single_html_image"
            continue
        index, anchor = matches[0]
        record["caption_page"] = index + 1
        page = document[index]
        occurrences = page.get_image_info(xrefs=True)
        boxes = [pymupdf.Rect(item["bbox"]) for item in occurrences]
        box = None if page.rotation else fresh_structure.centered_box(anchor, lines[index], page.rect, boxes)
        if box is None:
            record["reason"] = "no_unique_isolated_above_caption_raster"
            continue
        width, height = (images[0].get(field, "") for field in ("width", "height"))
        if not all(re.fullmatch(r"[1-9][0-9]{0,5}", value) for value in (width, height)):
            record["reason"] = "no_html_image_dimensions"
            continue
        ratio = box.width / box.height / (int(width) / int(height))
        if not 0.96 <= ratio <= 1 / 0.96:
            record["reason"] = "pdf_raster_aspect_differs_from_html"
            continue
        bounds = [round(value, 3) for value in box]
        pixmap = visual_sources.render_crop(page, bounds)
        rendered = visual_match.raster(Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples))
        original = fresh_structure.guarded_embedded_raster(page, box, occurrences, rendered)
        record.update(status="pdf_crop_proposed", bbox_pt=bounds, guarded_embedded_raster=original is not None)
        references.append(({"node": record["node"]}, rendered, original))
    return records, references


def summarize(documents, tools):
    inventory, table_sources, figure_sources = Counter(), Counter(), Counter()
    outcomes = {tool: {"tables": Counter(), "figures": Counter(), "native_changes": Counter(),
                       "native_inventory": Counter(), "table_evidence": Counter(),
                       "numeric_comparison": {"compared_cells": 0, "unassessed_cells": 0,
                                              "unassessed_reasons": Counter()}}
                for tool in tools}
    for document in documents:
        inventory.update(document["html_inventory"])
        table_sources.update(item["status"] for item in document["tables"])
        figure_sources.update(item["status"] for item in document["figures"])
        for tool, result in document["tools"].items():
            summary = outcomes[tool]
            if result["status"] not in {"returned", "empty"}:
                for axis in ("tables", "figures"):
                    count = sum(item["status"] != "uncovered" for item in document[axis])
                    if count:
                        summary[axis][result["status"]] += count
                continue
            for axis in ("tables", "figures"):
                summary[axis].update(item["status"] for item in result[axis].values())
            summary["native_inventory"].update(result.get("native_inventory", {}))
            for table in result["tables"].values():
                summary["native_changes"].update(table.get("changes", {}))
                if "numeric_comparison" in table:
                    numeric = table["numeric_comparison"]
                    for field in ("compared_cells", "unassessed_cells"):
                        summary["numeric_comparison"][field] += numeric[field]
                    summary["numeric_comparison"]["unassessed_reasons"].update(numeric["unassessed_reasons"])
                summary["table_evidence"]["with_selectable_rows"] += bool(table.get("selectable_rows"))
                summary["table_evidence"]["uniquely_mapped"] += "native_table" in table
                summary["table_evidence"]["matching_shape"] += table.get("shape_matches") is True
                summary["table_evidence"]["matching_cell_text"] += table.get("cell_text_matches") is True
    return {"html_inventory": inventory, "table_sources": table_sources, "figure_sources": figure_sources,
            "tool_outcomes": outcomes}


def assess(selection, lock, archive, root, runs):
    selection_hash = digest(selection.read_bytes())
    lock_data, archive_data = lock.read_bytes(), archive.read_bytes()
    lock_hash = digest(lock_data)
    frozen, published = read_json(lock_data), read_json(archive_data)
    require(published["selection_sha256"] == frozen["selection_sha256"] == selection_hash
            and published["reference_lock_sha256"] == lock_hash, "Archive input pins differ")
    rows_selected = selection_rows(selection)
    archived = {row["id"]: row for row in published["documents"]}
    require(len(archived) == len(published["documents"]) == len(rows_selected)
            and archived.keys() == {row["id"] for row in rows_selected} == frozen["documents"].keys(),
            "Archive document inventory differs")
    books = [row for row in rows_selected if row["source_kind"] == "html" and row["stratum"] == "open-book"]
    require(books, "No open book HTML inputs")
    tools = published["tools"]
    require({tool: pin["version"] for tool, pin in tools.items()} == frozen["converter_versions"],
            "Archive converter versions differ")
    expected_inputs = [{"id": row["id"], "sha256": {"pdf": row["pdf_sha256"]}} for row in books]
    ledgers = {}
    for tool in tools:
        pin, ledgers[tool] = ledger(runs / tool, tool, expected_inputs)
        require(pin == tools[tool], f"Archived ledger differs for {tool}")

    documents = []
    for row in books:
        identifier = row["id"]
        pdf = (root / "pdfs" / f"{identifier}.pdf").read_bytes()
        html = (root / "sources" / f"{identifier}.{row['source_suffix']}").read_bytes()
        pin = frozen["documents"][identifier]
        require(digest(pdf) == row["pdf_sha256"] == pin["pdf_sha256"]
                and digest(html) == row["source_sha256"] == pin["source_sha256"],
                f"Archived inputs differ for {identifier}")
        parser = BookHTML()
        parser.feed(html.decode("utf-8-sig"))
        parser.close()
        elements = [node for node in _visible(parser.root) if _tag(node) == "table"]
        tables = [list(rows(node)) for node in elements]
        figures = [node for node in _visible(parser.root) if _tag(node) == "figure"]
        counts = {**table_inventory(tables), "figures": len(figures)}
        for metric, lock_field in (("tables", "source_tables"), ("rows", "source_table_rows"),
                                   ("cells", "source_table_cells"), ("figures", "source_figures")):
            require(counts[metric] == pin["evidence"][lock_field],
                    f"HTML {metric} inventory differs for {identifier}: {counts[metric]}")
        keys = source_keys(tables)
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            pdf_hits = pdf_witnesses(document, keys)
            sources = [{"id": f"table-{index}", "row_cell_counts": [len(cells) for _, cells in table],
                        "caption_present": any(_tag(child) == "caption" for child in element),
                        **corroborate(table, witnesses, pdf_hits)}
                       for index, (element, table, witnesses) in enumerate(zip(elements, tables, keys, strict=True), 1)]
            figure_sources, references = figure_references(document, figures)

        outputs = {}
        for tool in tools:
            folder = runs / tool
            actual, _ = artifact(folder, identifier, ledgers[tool][identifier])
            require(actual == archived[identifier]["tools"][tool]["artifact"],
                    f"Archived artifact differs for {tool}/{identifier}")
            result = {"status": actual["status"], "tables": {}, "figures": {}}
            if actual["status"] in {"returned", "empty"}:
                epub, _ = bind_output(folder, identifier, actual)
                result.update(check_tables(epub, elements, tables, sources, keys))
                if references:
                    result["figures"], result["raster_inventory"] = fresh_structure.check_figures(epub, references)
                bind_output(folder, identifier, actual)
            outputs[tool] = result
        documents.append({"id": identifier, "html_inventory": counts, "tables": sources,
                          "figures": figure_sources, "tools": outputs})
    for tool in tools:
        require(digest((runs / tool / "run.jsonl").read_bytes()) == tools[tool]["ledger_sha256"],
                f"Ledger changed during assessment for {tool}")
    return {"version": 1, "official": False, "scope": "exploratory fresh25 HTML book structure diagnostic",
            "selection_sha256": selection_hash, "reference_lock_sha256": lock_hash,
            "archive_sha256": digest(archive_data), "archive_tools": tools, "limitations": LIMITATIONS,
            "aggregate": summarize(documents, tools), "documents": documents}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", default=Path("docs/fresh25-selection.json"), type=Path)
    parser.add_argument("--lock", default=Path("docs/fresh25-lock.json"), type=Path)
    parser.add_argument("--archive", default=Path("docs/fresh25.json"), type=Path)
    for name in ("sources", "runs", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args(argv)
    result = assess(args.selection, args.lock, args.archive, args.sources, args.runs)
    write_new(args.output, result)
    print(json.dumps(result["aggregate"], indent=2))


if __name__ == "__main__":
    main()
