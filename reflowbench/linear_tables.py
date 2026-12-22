"""Probe table values in fixed, independently bounded paragraph sequences."""

from collections import Counter, defaultdict
import re
import unicodedata

from .epub import _tag, _value
from .object_calibration import _caption_key, _cell_key
from .semantic_score import Spine, _read


def _tables(graph):
    return {node["id"]: node for node in graph["nodes"]
            if node["kind"] == "table" and node.get("rows")
            and all(isinstance(row, list) for row in node["rows"])}


def _value_key(text):
    # Permit typographic spacing around equality in group labels.
    return _cell_key(re.sub(r"\s*=\s*", "=", text))


def _corner_parts(source):
    """Recognize a separately transcribed two-label corner cell."""
    rows = source.get("transcription")
    if not rows or not rows[0] or not source["rows"][0]:
        return ()
    label = unicodedata.normalize("NFKC", rows[0][0])
    parts = tuple(re.sub(r"[_{} ]", "", part) for part in label.split(" / "))
    return parts if len(parts) == 2 and all(parts) and "".join(parts) == source["rows"][0][0]["text"] else ()


def _marker(caption):
    links = {link["href"] for link in caption.get("links", [])
             if link.get("href", "").startswith(("https://", "http://"))}
    return next(iter(links)) if len(links) == 1 else None


def locate(spine, graph):
    """Return independently located source slots as original spine elements.

    Keys are table ID and zero-based (source row, cell within that row). Each
    slot supplies a tuple of whole-value elements. The split corner case
    exposes both elements in reading order. Check the raw elements when
    assessing payloads such as scripts or mathematical notation.
    """
    by_id = {node["id"]: node for node in graph["nodes"]}
    siblings = defaultdict(list)
    text = {}
    for node in spine.path:
        parent = spine.parent[node]
        if parent is not None:
            siblings[parent].append(node)
        if _tag(node) == "p":
            value = _value(node)
            if value and not any(_tag(child) in {"img", "svg", "table", "figure"} for child in node.iter()):
                text[node] = value

    regions = defaultdict(list)
    markers = Counter(text.values())
    sources = _tables(graph)
    caption_keys = defaultdict(list)
    for ident, source in sources.items():
        if len(source.get("captions", ())) != 1:
            continue
        caption = by_id[source["captions"][0]]
        key = _caption_key(caption["text"])
        marker = _marker(caption)
        if key and marker and markers[marker] == 1:
            caption_keys[key].append((ident, marker))

    for parent, children in siblings.items():
        if any(_tag(ancestor) in {"table", "figure"} or ancestor.get("role") in {"table", "figure"}
               for ancestor in spine.ancestors(parent)):
            continue
        indices = {text[node]: i for i, node in enumerate(children) if node in text and markers[text[node]] == 1}
        for start, node in enumerate(children):
            if node not in text:
                continue
            title = []
            for end in range(start, min(start + 3, len(children))):
                term = children[end]
                if term not in text or text[term].startswith(("https://", "http://")):
                    break
                title.append(text[term])
                for ident, marker in caption_keys.get(_caption_key(" ".join(title)), ()):
                    stop = indices.get(marker, -1)
                    if stop > end:
                        regions[ident].append(children[end + 1:stop])

    region_claims = Counter(tuple(choices[0]) for choices in regions.values() if len(choices) == 1)
    result = {}
    for ident, choices in regions.items():
        if len(choices) != 1 or region_claims[tuple(choices[0])] != 1:
            continue
        slots = [(y, x) for y, row in enumerate(sources[ident]["rows"]) for x, _ in enumerate(row)]
        region = choices[0]
        if any(node not in text for node in region):
            continue
        elements = [(node,) for node in region]
        if len(region) == len(slots) + 1 and (corner := _corner_parts(sources[ident])):
            if tuple(text[node] for node in region[:2]) == corner:
                elements = [tuple(region[:2]), *elements[2:]]
        if len(elements) == len(slots):
            result[ident] = dict(zip(slots, elements, strict=True))
    return result


def score(epub_path, graph):
    """Return fixed-sequence table value comparisons with aggregate counts only."""
    spine = Spine(_read(epub_path)[0])
    streams = locate(spine, graph)
    cells = Counter(dict.fromkeys(("pass", "fail", "unassessed"), 0))
    tables = Counter(dict.fromkeys(cells, 0))
    split_cells = 0
    for ident, source in _tables(graph).items():
        stream = streams.get(ident)
        if stream is None:
            tables["unassessed"] += 1
            cells["unassessed"] += sum(map(len, source["rows"]))
            continue
        faithful = True
        for (y, x), nodes in stream.items():
            source_value = _value_key(source["rows"][y][x]["text"])
            shown = _value_key("".join(_value(node) for node in nodes))
            match = source_value == shown
            faithful &= match
            cells["pass" if match else "fail"] += 1
            split_cells += len(nodes) > 1
        tables["pass" if faithful else "fail"] += 1
    return {"version": 1, "fixed_sequence_tables": dict(tables), "ordered_cell_values": dict(cells),
            "split_corner_cells": split_cells}
