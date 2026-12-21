#!/usr/bin/env python3
"""Inventory publication structure from pinned local JATS files."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree as ET


def content(element):
    if element is None:
        return None
    fragments = [element.text or ""]
    for child in element:
        if child.tag not in {"table", "table-wrap"}:
            fragments.append(content(child))
        fragments.append(child.tail or "")
    return "".join(fragments)


def fields(element, *tags):
    return {tag: (content(element.find(tag)) or "").strip() for tag in tags}


def structure(data):
    root = ET.fromstring(data)
    body = root.find("body")
    if body is None:
        raise ValueError("Expected a JATS article body")
    elements = list(root.iter())
    locations = {element: index for index, element in enumerate(elements, 1)}
    parents = {child: element for element in elements for child in element}
    body_elements = set(body.iter())
    targets = defaultdict(list)
    for element in elements:
        if element.get("id"):
            targets[element.get("id")].append(element)

    def ancestor(element, tags):
        current = parents.get(element)
        while current is not None and current.tag not in tags:
            current = parents.get(current)
        return current

    def anchor(element):
        return {"node": locations[element], "id": element.get("id"), "tag": element.tag}

    def resolve(identifier):
        matches = targets.get(identifier, [])
        if len(matches) == 1:
            status = "body" if matches[0] in body_elements else "outside_body"
        else:
            status = "ambiguous" if matches else "unresolved"
        return {"rid": identifier, "status": status, "targets": [anchor(el) for el in matches]}

    sections, tables, figures, xrefs = [], [], [], []
    for element in body.iter():
        if element.tag == "sec":
            sections.append({
                **anchor(element), **fields(element, "label", "title"),
                "parent_section": locations.get(ancestor(element, {"sec"})),
            })
        elif element.tag == "table-wrap":
            tables.append({**anchor(element), **fields(element, "label", "caption")})
        elif element.tag == "table":
            rows = []
            for row in element.iter("tr"):
                if ancestor(row, {"table"}) is not element:
                    continue
                rows.append({
                    "group": parents[row].tag,
                    "cells": [
                        {**anchor(cell), "text": content(cell).strip(),
                         "rowspan": cell.get("rowspan", "1"),
                         "colspan": cell.get("colspan", "1"),
                         "headers": cell.get("headers", "").split(), "scope": cell.get("scope")}
                        for cell in row if cell.tag in {"td", "th"}
                    ],
                })
            tables.append({
                **anchor(element),
                "wrapper": locations.get(ancestor(element, {"table-wrap"})),
                "parent_table": locations.get(ancestor(element, {"table"})),
                "rows": rows,
            })
        elif element.tag == "fig":
            figures.append({**anchor(element), **fields(element, "label", "caption")})
        elif element.tag == "xref":
            identifiers = element.get("rid", "").split() or [None]
            xrefs.append({
                **anchor(element), "text": content(element).strip(), "ref_type": element.get("ref-type"),
                "section": locations.get(ancestor(element, {"sec"})),
                "references": [resolve(identifier) for identifier in identifiers],
            })
    return {"sections": sections, "tables": tables, "figures": figures, "xrefs": xrefs}


def counts(record):
    rows = [row for table in record["tables"] for row in table.get("rows", [])]
    cells = [cell for row in rows for cell in row["cells"]]
    return {
        "sections": len(record["sections"]),
        "table_wrappers": sum(table["tag"] == "table-wrap" for table in record["tables"]),
        "tables": sum(table["tag"] == "table" for table in record["tables"]),
        "nested_tables": sum(table.get("parent_table") is not None for table in record["tables"]),
        "table_rows": len(rows),
        "table_cells": len(cells),
        "table_headers": sum(cell["tag"] == "th" for cell in cells),
        "cells_with_explicit_spans": sum(cell["rowspan"] != "1" or cell["colspan"] != "1" for cell in cells),
        "figures": len(record["figures"]),
        "xrefs": len(record["xrefs"]),
        "multi_target_xrefs": sum(len(xref["references"]) > 1 for xref in record["xrefs"]),
        "xref_targets": dict(Counter(ref["status"] for xref in record["xrefs"] for ref in xref["references"])),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--manifest", type=Path, default=Path("docs/source-draft-pilot.json"))
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_bytes())
    args.output.mkdir(parents=True, exist_ok=True)
    summary = []
    for entry in manifest["drafts"]:
        candidate_id = entry["candidate_id"]
        data = (args.xml / f"{candidate_id}.xml").read_bytes()
        digest = sha256(data).hexdigest()
        if digest != entry["jats_sha256"]:
            raise ValueError(f"{candidate_id} JATS hash differs from the pilot manifest")
        record = structure(data)
        (args.output / f"{candidate_id}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        summary.append({"candidate_id": candidate_id, "jats_sha256": digest, **counts(record)})
    print(json.dumps({"status": "unreviewed", "articles": summary}, indent=2))


if __name__ == "__main__":
    main()
