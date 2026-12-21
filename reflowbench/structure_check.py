"""Check EPUB spine structure against a local JATS evidence inventory."""

import argparse
import json
import re
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from .epub import _SKIP, _label, _tag, _target, _text


_STRUCTURE_SKIP = _SKIP - {"svg"}


def _value(node, *, cell=False):
    return _label("".join(_text(node, skip_tables=cell)))


def _caption_matches(source, actual):
    caption = _label(source.get("caption", ""))
    label = _label(source.get("label", ""))
    return bool(caption and actual in {caption, _label(f"{label} {caption}"),
                                       _label(f"{label}. {caption}")})


def _read(path):
    with ZipFile(path) as archive:
        container = ET.fromstring(archive.read("META-INF/container.xml"))
        package = container.find(".//{*}rootfile").attrib["full-path"]
        root = ET.fromstring(archive.read(package))
        manifest = {item.attrib["id"]: item for item in root.findall("./{*}manifest/{*}item")}
        members = set(archive.namelist())
        for reference in root.findall("./{*}spine/{*}itemref"):
            item = manifest[reference.attrib["idref"]]
            if "nav" in item.get("properties", "").split():
                continue
            if item.get("media-type") != "application/xhtml+xml":
                raise ValueError("Unsupported non-XHTML spine item")
            chapter, _ = _target(package, item.attrib["href"])
            body = ET.fromstring(archive.read(chapter)).find("{*}body")
            if body is None:
                raise ValueError("Missing XHTML body")
            yield chapter, body, members, archive


def _visible_structure(node):
    if "hidden" in node.attrib or _tag(node) in _STRUCTURE_SKIP:
        return
    yield node
    for child in node:
        yield from _visible_structure(child)


def _index(path, report, *, hash_images):
    positions, parents = {}, {}
    candidates = defaultdict(list)
    assets = defaultdict(list)

    def ancestor(node, tags):
        node = parents.get(node)
        while node is not None and _tag(node) not in tags:
            node = parents.get(node)
        return node

    hashes = {}
    for chapter, body, members, archive in _read(path):
        for node in _visible_structure(body):
            positions[node] = len(positions)
            parents.update((child, node) for child in node)
            tag = _tag(node)
            if re.fullmatch(r"h[1-6]", tag):
                candidates["sec"].append(node)
            elif tag in {"table", "figure", "tr", "caption", "figcaption"}:
                candidates[tag].append(node)
            elif tag in {"img", "image", "object", "source"}:
                if tag == "source" and _tag(parents[node]) != "picture":
                    continue
                if tag == "object" and not node.get("type", "").startswith("image/"):
                    continue
                references = [ref for ref in (node.get("src"), node.get("href"),
                              node.get("{http://www.w3.org/1999/xlink}href"),
                              node.get("data")) if ref]
                figure = ancestor(node, {"figure"})
                if node.get("srcset"):
                    report("review", "asset", chapter=chapter, reason="srcset not inventoried")
                if not references and tag != "source" and not node.get("srcset"):
                    report("fail", "asset", chapter=chapter, reason="missing image reference")
                for ref in references:
                    if ref.startswith("data:image/"):
                        assets[figure].append(None)
                        continue
                    target = _target(chapter, ref)
                    if target is None:
                        report("review", "asset", chapter=chapter, reason="external reference")
                    elif target[0] not in members:
                        report("fail", "asset", chapter=chapter, member=target[0])
                    else:
                        member = target[0]
                        if figure is not None and hash_images and member not in hashes:
                            hashes[member] = sha256(archive.read(member)).hexdigest()
                        assets[figure].append(hashes.get(member))
    return positions, parents, candidates, assets, ancestor


def _table_rows(source):
    return [[_label(cell["text"]) for cell in row["cells"]] for row in source["rows"]]


def evaluate(epub_path, evidence_dict):
    """Return an unreviewed diagnostic with pass, fail and review counts."""
    details = []

    def report(status, check, **fields):
        details.append({"status": status, "check": check, **fields})

    hash_images = any("image_sha256" in figure for figure in evidence_dict["figures"])
    try:
        positions, parents, candidates, assets, ancestor = _index(epub_path, report, hash_images=hash_images)
    except (BadZipFile, ET.ParseError, KeyError, AttributeError, ValueError, TypeError) as error:
        report("review", "epub", reason=str(error))
        positions = None

    if positions is not None:
        _evaluate(evidence_dict, positions, parents, candidates, assets, ancestor, report)
    counts = Counter(detail["status"] for detail in details)
    status = "fail" if counts["fail"] else "review" if counts["review"] else "pass"
    return {"status": status, "counts": {key: counts[key] for key in ("pass", "fail", "review")},
            "details": details}


def _evaluate(evidence, positions, parents, candidates, assets, ancestor, report):
    rows = defaultdict(list)
    for row in candidates["tr"]:
        cells = [cell for cell in row if cell in positions and _tag(cell) in {"td", "th"}]
        rows[ancestor(row, {"table"})].append((row, cells))

    def table_text(table):
        return [[_value(cell, cell=True) for cell in cells] for _, cells in rows[table]]

    def captions(node, tag):
        owner = {"figcaption": "figure", "caption": "table"}[tag]
        return [_value(caption) for caption in candidates[tag]
                if ancestor(caption, {owner}) is node]

    matched = {}
    used = set()
    records = sorted(evidence["sections"] + evidence["figures"] + evidence["tables"],
                     key=lambda source: source["node"])
    source_tables = {source["node"]: source for source in evidence["tables"] if "rows" in source}
    wrappers = {source["node"]: source for source in evidence["tables"] if source["tag"] == "table-wrap"}
    wrapper_tables = Counter(table["wrapper"] for table in source_tables.values()
                             if table.get("parent_table") is None)
    payload = {}
    for source in records:
        tag = source["tag"]
        identifier = source.get("id")
        node = source["node"]
        if tag == "table-wrap":
            continue
        pool = candidates["figure" if tag == "fig" else tag]
        wrapper = wrappers.get(source.get("wrapper"))
        wrapper_id = wrapper.get("id") if wrapper else None

        def identity(actual):
            if identifier and actual.get("id") == identifier:
                return True
            if tag == "sec" and identifier:
                owner = ancestor(actual, {"section", "div", "article"})
                return owner is not None and owner.get("id") == identifier
            if tag == "table" and wrapper_id and wrapper_tables[source["wrapper"]] == 1:
                owner = ancestor(actual, {"section", "div", "figure"})
                return (source.get("parent_table") is None and
                        (actual.get("id") == wrapper_id or
                         (owner is not None and owner.get("id") == wrapper_id)))
            return False

        def signature(actual):
            if tag == "sec":
                return bool(source["title"]) and _value(actual) == _label(source["title"])
            if tag == "fig":
                return any(_caption_matches(source, value) for value in captions(actual, "figcaption"))
            return (bool(source["rows"]) and table_text(actual) == _table_rows(source)) or (
                wrapper is not None and wrapper_tables[source["wrapper"]] == 1 and
                source.get("parent_table") is None and
                any(_caption_matches(wrapper, value) for value in captions(actual, "caption")))

        exact = [actual for actual in pool if identity(actual)]
        options = exact or [actual for actual in pool if signature(actual)]
        payload[node] = (source, options)

    claims = Counter(options[0] for _, options in payload.values() if len(options) == 1)
    for node, (source, options) in payload.items():
        if len(options) != 1 or claims[options[0]] != 1:
            report("review", "mapping", source=node, tag=source["tag"],
                   reason="ambiguous match" if options else "no exact anchor")
            continue
        matched[node] = options[0]
        used.add(options[0])
        report("pass", "mapping", source=node, tag=source["tag"], spine_node=positions[options[0]])

    def outcome(check, condition, source, **fields):
        report("pass" if condition else "fail", check, source=source, **fields)

    for node, actual in matched.items():
        source, _ = payload[node]
        tag = source["tag"]
        if tag == "sec":
            if source["title"]:
                outcome("heading", _value(actual) == _label(source["title"]), node,
                        expected=_label(source["title"]), actual=_value(actual))
            else:
                report("review", "heading", source=node, reason="untitled source section")
            parent = matched.get(source.get("parent_section"))
            if parent is not None:
                outcome("heading_level", int(_tag(actual)[1]) > int(_tag(parent)[1]), node,
                        parent=source["parent_section"], levels=[_tag(parent), _tag(actual)])
        elif tag == "fig":
            values = captions(actual, "figcaption")
            if source["caption"]:
                outcome("figure_caption", len(values) == 1 and _caption_matches(source, values[0]),
                        node, actual=values)
            if not assets[actual]:
                report("review", "figure_asset", source=node, reason="no packaged image reference identified")
            else:
                report("pass", "figure_asset", source=node, images=len(assets[actual]),
                       image_content="digest_check" if "image_sha256" in source else "unverified")
            if "image_sha256" in source:
                expected = source["image_sha256"]
                observed = assets[actual]
                if not observed or None in observed:
                    report("review", "figure_image", source=node, reason="image bytes unavailable")
                else:
                    outcome("figure_image", Counter(expected) == Counter(observed), node,
                            expected=expected, actual=observed)
        else:
            _compare_table(source, rows[actual], parents, outcome, report)
            expected_parent = source.get("parent_table")
            actual_parent = ancestor(actual, {"table"})
            if expected_parent is None:
                outcome("table_nesting", actual_parent is None, node)
            elif expected_parent in matched:
                outcome("table_nesting", actual_parent is matched[expected_parent], node)
                if actual_parent is matched[expected_parent]:
                    earlier = [(cell["node"], r, c) for r, row in enumerate(source_tables[expected_parent]["rows"])
                               for c, cell in enumerate(row["cells"]) if cell["node"] < node]
                    if earlier:
                        _, r, c = max(earlier)
                        table_rows = rows[actual_parent]
                        expected_cell = table_rows[r][1][c] if r < len(table_rows) and c < len(table_rows[r][1]) else None
                        outcome("nested_table_cell", expected_cell is not None and
                                ancestor(actual, {"td", "th"}) is expected_cell, node,
                                row=r + 1, column=c + 1)
            else:
                report("review", "table_nesting", source=node, reason="source parent is unmapped")

    for node, wrapper in wrappers.items():
        children = [matched[child] for child, table in source_tables.items()
                    if table.get("wrapper") == node and table.get("parent_table") is None
                    and child in matched]
        if not wrapper["caption"]:
            if not children:
                report("review", "table_wrapper", source=node, reason="no mapped table")
            continue
        if len(children) == 1 and wrapper_tables[node] == 1:
            values = captions(children[0], "caption")
            if not values:
                report("review", "table_caption", source=node, reason="no native table caption")
            else:
                outcome("table_caption", len(values) == 1 and _caption_matches(wrapper, values[0]),
                        node, actual=values)
        else:
            report("review", "table_caption", source=node, reason="wrapper association unresolved")

    sequence = [(node, positions[actual]) for node, actual in sorted(matched.items())]
    strict = evidence.get("strict_float_order", False)
    for (previous, left), (current, right) in zip(sequence, sequence[1:]):
        floats = any(payload[node][0]["tag"] != "sec" for node in (previous, current))
        if floats and not strict:
            report("pass" if left < right else "review", "reading_order", source=current,
                   follows=previous, spine_nodes=[left, right], movable_floats=True)
    ordered = sequence if strict else [entry for entry in sequence if payload[entry[0]][0]["tag"] == "sec"]
    for (previous, left), (current, right) in zip(ordered, ordered[1:]):
        outcome("reading_order", left < right, current, follows=previous, spine_nodes=[left, right])
    for tag in ("sec", "figure", "table"):
        unmatched = sum(node not in used for node in candidates[tag])
        if unmatched:
            report("review", "unmapped_epub", tag=tag, count=unmatched)


def _compare_table(source, actual_rows, parents, outcome, report):
    node = source["node"]
    expected_rows = source["rows"]
    expected_headers, actual_headers = defaultdict(list), defaultdict(list)
    for r, row in enumerate(expected_rows):
        for c, cell in enumerate(row["cells"]):
            if cell.get("id") and cell["tag"] == "th":
                expected_headers[cell["id"]].append((r, c))
    for r, (_, cells) in enumerate(actual_rows):
        for c, cell in enumerate(cells):
            if cell.get("id") and _tag(cell) == "th":
                actual_headers[cell.get("id")].append((r, c))

    outcome("table_row_count", len(expected_rows) == len(actual_rows), node,
            expected=len(expected_rows), actual=len(actual_rows))
    for row_index, (expected, (row, cells)) in enumerate(zip(expected_rows, actual_rows), 1):
        parent = parents[row]
        groups = {"tbody", "table"}
        actual_group = _tag(parent)
        expected_group = expected["group"]
        outcome("table_row_group", actual_group == expected_group or
                {actual_group, expected_group} <= groups, node, row=row_index)
        outcome("table_cell_count", len(expected["cells"]) == len(cells), node, row=row_index,
                expected=len(expected["cells"]), actual=len(cells))
        for column, (cell, element) in enumerate(zip(expected["cells"], cells), 1):
            left = {"text": _label(cell["text"]), "tag": cell["tag"], "rowspan": cell["rowspan"],
                    "colspan": cell["colspan"], "scope": cell["scope"]}
            right = {"text": _value(element, cell=True), "tag": _tag(element),
                     "rowspan": element.get("rowspan", "1"), "colspan": element.get("colspan", "1"),
                     "scope": element.get("scope")}
            outcome("table_cell", left == right, node, row=row_index, column=column,
                    **({"expected": left, "actual": right} if left != right else {}))
            expected_refs = cell["headers"]
            actual_refs = element.get("headers", "").split()
            if any(len(expected_headers[ref]) != 1 for ref in expected_refs):
                report("review", "table_headers", source=node, row=row_index, column=column,
                       reason="source header references lack unique table-local targets")
            elif expected_refs or actual_refs:
                expected_targets = [expected_headers[ref] for ref in expected_refs]
                actual_targets = [actual_headers[ref] for ref in actual_refs]
                outcome("table_headers", expected_targets == actual_targets, node,
                        row=row_index, column=column,
                        expected=expected_refs, actual=actual_refs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("epub", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.epub, json.loads(args.evidence.read_bytes())),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
