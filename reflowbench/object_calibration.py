"""Deterministic table and figure probes for effective reference graphs."""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .epub import _tag, _value
from .layer_objects import normalized, tally
from .semantic_score import Spine, _flat, _read

TABLE_AXES = ("cell_content", "relationships", "header_associations", "caption_text", "association")
FIGURE_AXES = ("caption_text", "caption_markup_binding", "association", "accessible_equivalent")
_MEDIA = {"img", "svg", "object"}
_CAPTION = {"caption", "figcaption", "p", "div"}
_NUMERIC = re.compile(r"([+-]?(?:\d+(?:\.\d+)?|\.\d+))(?:(?:[eE]|\s*×\s*10)([+-]?\d{1,4}))?")
_SCIENTIFIC_SUPERSCRIPTS = re.compile(r"(×\s*10)([⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+)$")


def _text(text):
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
    return re.sub(r"\s+", "", text.translate(str.maketrans("−–", "--")))


def _cell_key(text):
    value = " ".join(unicodedata.normalize("NFC", text).split())
    notation = _SCIENTIFIC_SUPERSCRIPTS.sub(lambda m: m[1] + unicodedata.normalize("NFKC", m[2]), value)
    number = _NUMERIC.fullmatch(notation.translate(str.maketrans("−–", "--")))
    if number:
        try:
            return Decimal(number[1] + "e" + (number[2] or "0"))
        except InvalidOperation:
            pass
    return value


def _caption_key(text):
    text = re.sub(r"https?://(?:dx\.)?doi\.org/\S+", "", text)
    text = re.sub(r"^(fig(?:ure)?\.?|table)\s*(\d+)\s*[.:]?\s*",
                  lambda m: ("table" if m[1] == "table" else "fig") + m[2] + ":",
                  normalized(text))
    return _text(text)


def _caption_contains(actual, expected):
    return bool(expected) and (actual == expected or
                               (len(expected) >= 40 and actual.startswith(expected)))


def _span(raw):
    try:
        return max(1, min(int(raw), 1000))
    except (TypeError, ValueError):
        return 1


@dataclass
class Cell:
    text: object
    role: str = ""
    height: int = 1
    width: int = 1
    node: object = None
    group: object = None


def _source_rows(table):
    rows = table.get("rows", [])
    if rows and all(isinstance(row, list) for row in rows):
        return [[Cell(_cell_key(c["text"]), c.get("role", "") if c.get("role") != "cell" else "", _span(c.get("rowspan")),
                      _span(c.get("colspan"))) for c in row] for row in rows]
    if rows and table.get("columns") and all("permissions" in row for row in rows):
        return [[Cell("", "column-header"), *(Cell(_cell_key(c), "column-header")
                 for c in table["columns"])], *[
            [Cell(_cell_key(row["license"]), "row-header"),
             *(Cell("yes" if value else "no") for value in row["permissions"])] for row in rows
        ]]
    return []


def _kind(node):
    return node.get("role", "").split()[0] if node.get("role", "").split() else _tag(node)


def _table_rows(table, spine, permissions):
    rows = []
    roles = {"columnheader": "column-header", "rowheader": "row-header"}
    for row in table.iter():
        if row not in spine.path or _kind(row) not in {"tr", "row"}:
            continue
        if next((n for n in spine.ancestors(spine.parent[row]) if _kind(n) == "table"), None) is not table:
            continue
        cells = []
        for node in row:
            kind = _kind(node)
            if node not in spine.path or kind not in {"td", "th", "cell", *roles}:
                continue
            scope = node.get("scope", "")
            role = roles.get(kind, {"col": "column-header", "row": "row-header"}.get(scope, scope))
            group = spine.parent[row]
            if kind == "th" and not role:
                in_head = _tag(group) == "thead"
                role = "column-header" if in_head or all(_tag(n) == "th" for n in row) else "row-header"
            text = _value(node)
            if not text:
                text = " ".join(n.get("alt", "") for n in node.iter() if n in spine.path)
            if permissions:
                text = _permission(text)
            cells.append(Cell(_cell_key(text), role, _span(node.get("rowspan", node.get("aria-rowspan"))),
                              _span(node.get("colspan", node.get("aria-colspan"))), node, group))
        rows.append(cells)
    return rows


def _card_rows(table, spine, provenance=None):
    """Read row cards whose HTML separates labels from their values."""
    if _tag(table) not in {"div", "section", "ul", "ol"}:
        return []
    rows = []
    evidence = {}
    for row in table:
        if row not in spine.path:
            continue
        if _tag(row) not in {"div", "section", "li"}:
            return []
        cells = []
        labeled = False
        for node in row:
            if node not in spine.path:
                continue
            if _tag(node) not in {"p", "div"}:
                return []
            first = next((child for child in node if child in spine.path), None)
            label = first if first is not None and not (node.text or "").strip() and _value(first).endswith(":") else None
            labels = tuple(_cell_key(part.strip().rstrip(":")) for part in _value(label).split("·")) if label is not None else ()
            value = _flat(node, {label}).strip()
            title = ""
            if not cells and "·" in value:
                title, value = value.split("·", 1)
                cells.append((_cell_key(title), (), True))
            elif label is None:
                return []
            cells.append((_cell_key(value), labels, False))
            evidence[node] = (label, value.strip(), title.strip())
            labeled |= bool(labels)
        if len(cells) < 3 or not labeled or not cells[0][2]:
            return []
        rows.append(cells)
    if provenance is not None:
        provenance.update(evidence)
    return rows


def _card_axes(source, cards):
    grid = _layout(source)
    data = [[] for _ in source]
    for (y, x), cell in grid.items():
        if not cell.role or cell.role == "row-header":
            labels = {grid[h].text for h in _headers(grid, (y, x)) if h != (y, 0)} if x else set()
            data[y].append((cell.text, labels, x == 0))
    data = [row for row in data if any(not header for _, _, header in row)]
    actual = Counter(value for row in cards for value, _, _ in row)
    actual.update({label: 1 for row in cards for _, labels, _ in row for label in labels})
    expected = _inventory(source)
    contents = actual == expected
    positioned = Counter((row, col, value) for row, cells in enumerate(data)
                         for col, (value, _, _) in enumerate(cells))
    rendered = Counter((row, col, value) for row, cells in enumerate(cards)
                       for col, (value, _, _) in enumerate(cells))
    expected_labeled = Counter((row, col, value, frozenset(labels), header) for row, cells in enumerate(data)
                               for col, (value, labels, header) in enumerate(cells))
    shown_labeled = Counter((row, col, value, frozenset(labels), header) for row, cells in enumerate(cards)
                            for col, (value, labels, header) in enumerate(cells))
    relationships = expected_labeled == shown_labeled
    return {"cell_content": contents, "relationships": relationships,
            "header_associations": relationships}, {
        "source_values": positioned.total(), "positioned_values": (positioned & rendered).total(),
        "labeled_values": (expected_labeled & shown_labeled).total(),
    }


def _permission(text):
    key = normalized(text).strip("\ufe0f\ufe0e")
    if key in {"✓", "✔", "☑", "oui", "yes", "autorisé", "autorisée"}:
        return "yes"
    if key in {"✕", "✗", "✘", "×", "❌", "non", "no", "interdit", "interdite"}:
        return "no"
    return text


def _layout(rows):
    cells, occupied = {}, set()
    for y, row in enumerate(rows):
        x = 0
        for cell in row:
            while (y, x) in occupied:
                x += 1
            cells[y, x] = cell
            slots = {(yy, xx) for yy in range(y, y + cell.height) for xx in range(x, x + cell.width)}
            if slots & occupied or y + cell.height > len(rows):
                return {}
            occupied.update(slots)
            x += cell.width
    return cells


def _headers(grid, position, explicit=False):
    y, x = position
    current = grid[position]
    if explicit and "headers" in current.node.attrib:
        ids = current.node.get("headers", "").split()
        matches = {identifier: [p for p, c in grid.items() if c.role and c.node.get("id") == identifier]
                   for identifier in ids}
        if any(len(group) != 1 or group[0] == position for group in matches.values()):
            return None
        return {match[0] for match in matches.values()}
    return {(yy, xx) for (yy, xx), c in grid.items()
            if (c.role in {"column-header", "colgroup"} and yy < y
                and xx <= x < xx + c.width)
            or (c.role == "row-header" and xx < x and yy <= y < yy + c.height)
            or (c.role == "rowgroup" and xx < x and yy <= y and c.group is current.group)}


def _inventory(rows):
    return Counter(c.text for row in rows for c in row if c.text != "")


def _agreement(expected, actual):
    common = (expected & actual).total()
    return 2 * common / (expected.total() + actual.total()) if common else 0


def _table_axes(source_rows, output_rows):
    inventory = _inventory(source_rows) == _inventory(output_rows)
    expected, actual = _layout(source_rows), _layout(output_rows)
    placement = lambda grid: {p: (c.text, c.height, c.width) for p, c in grid.items()}
    relationships = bool(expected) and placement(expected) == placement(actual)
    explicit = any(c.role for c in expected.values())
    associations = None
    if explicit:
        associations = relationships and all(
            (headers := _headers(actual, p, explicit=True)) is not None
            and _headers(expected, p) <= headers
            and not any(h not in _headers(expected, p) and expected[h].role for h in headers)
            for p, cell in expected.items() if not cell.role
        )
        if associations:
            associations = all(actual[p].role in {
                cell.role, {"column-header": "colgroup", "row-header": "rowgroup"}.get(cell.role)
            } for p, cell in expected.items() if cell.role)
    return {"cell_content": inventory, "relationships": relationships,
            "header_associations": associations}


def _owner(node, spine):
    return next((n for n in spine.ancestors(node) if _kind(n) == "figure"), node)


def _caption_links(owner, item, spine, captions):
    linked = set()
    for node in {owner, item}:
        for attr in ("aria-labelledby", "aria-describedby"):
            for identifier in node.get(attr, "").split():
                target = spine.target((spine.path[node], identifier))
                if target is not None:
                    linked.add(target)
    for n in captions:
        if _tag(n) == "caption" and spine.parent[n] is item:
            linked.add(n)
        if _tag(n) == "figcaption" and spine.parent[n] is owner and _kind(owner) == "figure":
            linked.add(n)
    return linked


def _neighbors(node, spine):
    parent = spine.parent[node]
    if parent is None:
        return set()
    siblings = [child for child in parent if child in spine.path and
                (_value(child) or any(_tag(n) in _MEDIA | {"figure", "table"} and
                                     n in spine.path for n in child.iter()))]
    if node not in siblings:
        return set()
    i = siblings.index(node)
    return {siblings[j] for j in (i - 1, i + 1) if 0 <= j < len(siblings)}


def _caption_axes(expected, owner, item, spine, captions):
    if not expected:
        return dict.fromkeys(("caption_text", "association"), "not_applicable")

    def present(elements, key):
        return any(_caption_contains(captions.get(n, _caption_key(_value(n))), key) for n in elements)

    text = all(present(captions, key) for key in expected)
    if item is None:
        return {"caption_text": text, "association": None}
    linked = _caption_links(owner, item, spine, captions)
    if not linked:
        # A bounded visual alternative may put a caption immediately before or after
        # an independently identified object, including an image-only paragraph.
        linked = _neighbors(owner, spine)
    return {"caption_text": text, "association": all(present(linked, key) for key in expected)}


def _unique_best(scores):
    best = max(scores.values(), default=0)
    matches = [node for node, value in scores.items() if best and value == best]
    return matches[0] if len(matches) == 1 else None


def _ids(node):
    return {node["id"], *node.get("source_ids", [])}


def _alt(node):
    return node.get("alt") or node.get("aria-label") or next(
        (_value(n) for n in node if _tag(n) == "title"), "")


def _figure_identity(source, expected, item, owner):
    alternative = _alt(item)
    if _ids(source) & {item.get("id"), owner.get("id")}:
        return 2
    equivalent = source.get("equivalent")
    if equivalent and normalized(equivalent) == normalized(alternative):
        return 2
    if any(_caption_contains(_caption_key(alternative), key) for key in expected):
        return 1
    return 0


def _table_identity(source, expected, rows, item, owner, spine, captions, actual_rows):
    agreement = _agreement(_inventory(rows), _inventory(actual_rows))
    if agreement >= 0.5:
        return 2 + agreement
    if _ids(source) & {item.get("id"), owner.get("id")}:
        return 2
    if expected and _caption_axes(expected, owner, item, spine, captions)["association"]:
        return 1
    return 0


def _distinct(matches):
    claims = Counter(node for node in matches if node is not None)
    return [node if claims[node] == 1 else None for node in matches]


def score(epub_path, graph):
    """Count source obligations with support from spine XHTML. Omit all content."""
    spine = Spine(_read(epub_path)[0])
    by_id = {node["id"]: node for node in graph["nodes"]}
    for parent in list(spine.path):
        for node in parent:
            if _tag(node) == "svg" and "hidden" not in node.attrib:
                spine.parent[node], spine.path[node] = parent, spine.path[parent]
    captions = {node: _caption_key(_value(node)) for node in spine.path if _tag(node) in _CAPTION}
    tables = {node: _owner(node, spine) for node in spine.path if _kind(node) == "table"}
    cards = {node: rows for node in spine.path if (rows := _card_rows(node, spine))}
    candidates = tables | {node: _owner(node, spine) for node in cards}
    figures = {
        node: _owner(node, spine) for node in spine.path if _tag(node) in _MEDIA or _kind(node) == "img"
    }

    def keys(node):
        return {_caption_key(by_id[key]["text"]) for key in node.get("captions", [])}

    def table_result():
        sources = []
        matches = []
        for source in by_id.values():
            if source["kind"] != "table":
                continue
            rows, expected = _source_rows(source), keys(source)
            permissions = bool(source.get("columns"))
            output = {n: _table_rows(n, spine, permissions) for n in tables}
            output.update({node: [[Cell(value) for value, _, _ in row] for row in actual]
                           for node, actual in cards.items()})
            sources.append((rows, expected, output))
            matches.append(_unique_best({
                n: _table_identity(source, expected, rows, n, owner, spine, captions, output[n])
                for n, owner in candidates.items()
            }))
        results = []
        card_values = Counter(dict.fromkeys(("source_values", "positioned_values", "labeled_values"), 0))
        matches = _distinct(matches)
        for (rows, expected, output), item in zip(sources, matches):
            row = _caption_axes(expected, candidates.get(item), item, spine, captions)
            if item in cards and rows:
                axes, values = _card_axes(rows, cards[item])
                row.update(axes)
                card_values.update(values)
            elif item is not None and rows:
                row.update(_table_axes(rows, output[item]))
            results.append(row)
        return {**tally(results, TABLE_AXES), "table_markup_candidates": len(tables),
                "card_candidates": len(cards), "card_values": dict(card_values),
                "identified": sum(n is not None for n in matches)}

    def figure_result():
        sources = [(source, keys(source)) for source in by_id.values() if source["kind"] == "figure"]
        matches = _distinct([
            _unique_best({n: _figure_identity(source, expected, n, owner) for n, owner in figures.items()})
            for source, expected in sources
        ])
        results = []
        for (source, expected), item in zip(sources, matches):
            owner = figures.get(item)
            if owner is item and item is not None:
                parent = spine.parent[item]
                if parent is not None and not _value(parent) and _tag(parent) in {"a", "div", "p"}:
                    owner = parent
            row = _caption_axes(expected, owner, item, spine, captions)
            equivalent = source.get("equivalent")
            row["caption_markup_binding"] = row["association"]
            if item is not None and _figure_identity(source, expected, item, figures[item]) == 1:
                # An alt copied from the caption supplies a claimed binding only.
                if row["association"] is True:
                    row["association"] = None
            if expected and not figures:
                row["association"] = False
            if equivalent and item is not None:
                descriptions = {_alt(item), _alt(owner)}
                descriptions.update(_value(n) for n in _caption_links(owner, item, spine, captions))
                if normalized(equivalent) in {normalized(text) for text in descriptions}:
                    row["accessible_equivalent"] = True
                elif not any(text and not any(_caption_contains(_caption_key(text), key) for key in expected)
                             for text in descriptions):
                    row["accessible_equivalent"] = False
            results.append(row)
        return {**tally(results, FIGURE_AXES), "media_candidates": len(figures),
                "identified": sum(n is not None for n in matches)}

    return {"version": 1, "tables": table_result(), "figures": figure_result()}
