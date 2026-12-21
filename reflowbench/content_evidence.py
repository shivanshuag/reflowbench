"""Aggregate reviewed source obligations independently of ordinary text CER."""

import hashlib
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from zipfile import ZipFile

from .epub import _hidden, _row_cells, _tag, _target, _visible
from .math_quality import AXES

_TABLE_KINDS = {"table", "table-wrap"}
_TABLE_AXES = ("native_table", "cell_values", "structure")
_VISUAL_AXES = ("asset_presence", "visual", "accessible_equivalent")


def _summary(rows, axes):
    names = {True: "pass", False: "fail", None: "unresolved"}
    return {"obligations": len(rows), "axes": {
        axis: dict(Counter(names[row.get(axis)] for row in rows)) for axis in axes
    }}


def _math_rows(obligations, evidence, epub, result, side):
    if result is None or epub is None:
        return [{} for _ in obligations], Counter(unresolved=len(obligations))
    with epub.open("rb") as stream:
        epub_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    source_hash = evidence.get("source", {}).get("jats", {}).get("sha256")
    if (not isinstance(source_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", source_hash)
        or result.get("jats_sha256") != source_hash
        or result.get("epub_sha256", {}).get(side) != epub_hash):
        raise ValueError("Math result source or EPUB pin differs")
    formulas = [row for row in result["formulas"] if row["role"] == "disp-formula"]
    expected = [(row["id"], row["jats"]) for row in obligations]
    if [(row["id"], row["source_path"]) for row in formulas] != expected:
        raise ValueError("Math result display inventory differs from evidence")
    rows, representations = [], Counter()
    for formula in formulas:
        output = formula[side]
        axes = output["axes"]
        if set(axes) != set(AXES) or any(v is not None and type(v) is not bool for v in axes.values()):
            raise ValueError("Invalid math result axes")
        review = output.get("review")
        if review is not None and (
            review.get("jats_sha256") != source_hash or review.get("epub_sha256") != epub_hash
            or review.get("ordinal") != formula["ordinal"]
            or any(axes.get(k) is not v for k, v in review["axes"].items())
            or review.get("representation", output["representation"]) != output["representation"]
        ):
            raise ValueError("Math review pins or assessed values differ")
        representation = output["representation"]
        if representation not in {"image", "native_math", "text", "mixed", "other", "absent",
                                  "unresolved", "empty_gap"}:
            raise ValueError("Invalid math representation")
        representations[representation] += 1
        rows.append(axes)
    return rows, representations


def _chapters(archive):
    rootfile = ET.fromstring(archive.read("META-INF/container.xml")).find(".//{*}rootfile")
    opf = rootfile.attrib["full-path"]
    root = ET.fromstring(archive.read(opf))
    items = {item.get("id"): item for item in root.findall("./{*}manifest/{*}item")}
    for ref in root.findall("./{*}spine/{*}itemref"):
        item = items[ref.get("idref")]
        if "nav" in item.get("properties", "").split():
            continue
        path = _target(opf, item.attrib["href"])[0]
        body = ET.fromstring(archive.read(path)).find("{*}body")
        if body is not None:
            yield path, body


def _bindings(archive, obligations):
    """Use exact source IDs and published object DOI links inside object containers."""
    ids = {row["id"] for row in obligations if isinstance(row.get("id"), str)}
    doi_refs = {f"https://doi.org/{ref.removeprefix('info:doi/')}": row["id"]
                for row in obligations if row.get("id") in ids
                for ref in row.get("asset_references", [])
                if ref.startswith("info:doi/") and ref.rsplit("/", 1)[-1].removeprefix("journal.") == row["id"]}
    matches = defaultdict(set)
    has_native_table = False
    for path, body in _chapters(archive):
        visible = list(_visible(body))
        parents = {child: node for node in visible for child in node}
        has_native_table |= any(_tag(node) == "table" for node in visible)
        for node in visible:
            if node.get("id") in ids:
                matches[node.get("id")].add((path, node))
            identifier = doi_refs.get(node.get("href"))
            if identifier:
                ancestor = parents.get(node)
                while ancestor is not None and _tag(ancestor) not in {"figure", "table", "section", "body"}:
                    ancestor = parents.get(ancestor)
                if ancestor is not None and _tag(ancestor) in {"figure", "table"}:
                    matches[identifier].add((path, ancestor))
    return ({key: next(iter(nodes)) for key, nodes in matches.items() if len(nodes) == 1},
            has_native_table)


def _cell_text(node):
    if _hidden(node) or _tag(node) == "table":
        return ""
    value = (node.text or "") + "".join(_cell_text(child) + (child.tail or "") for child in node)
    tag = _tag(node)
    if tag in {"sup", "sub"}:
        return ("^" if tag == "sup" else "_") + "{" + value + "}"
    return value


def _normalize_cell(value):
    # Preserve position, mathematical roles, signs and scientific notation.
    return "".join(unicodedata.normalize("NFC", value).split()).replace("−", "-").replace("–", "-")


def _span(cell, attribute):
    raw = cell.get(attribute, "1")
    return int(raw) if re.fullmatch(r"[0-9]{1,6}", raw) else None


def _scope(cell, expected):
    scope = cell.get("scope")
    # An unscoped th in a row can participate in the implicit header algorithm.
    # Explicit row/rowgroup obligations require the corresponding declared scope.
    return scope == expected if expected else scope in {None, "col", "colgroup"}


def _table(row, binding, has_native_table):
    if binding is None:
        return {"native_table": False} if has_native_table is False else {}
    _, node = binding
    tables = [n for n in _visible(node) if _tag(n) == "table"]
    if not tables:
        # A bound card/image may still convey the cells and their relationships.
        return {"native_table": False}
    if len(tables) != 1:
        return {}
    result = {"native_table": True}
    expected = row.get("rows")
    if not expected:
        return result
    cells = list(_row_cells(tables[0]))
    same_shape = [len(r) for r in cells] == [len(r) for r in expected]
    pairs = [(source, cell) for erow, crow in zip(expected, cells)
             for source, cell in zip(erow, crow)]
    if not same_shape:
        result["cell_values"] = False
    elif not any(_tag(n) in {"img", "svg", "math", "table"}
                 for _, cell in pairs for child in cell for n in child.iter()):
        result["cell_values"] = all(
            _normalize_cell(source["text"]) == _normalize_cell(_cell_text(cell))
            for source, cell in pairs
        )
    result["structure"] = same_shape and all(
        _tag(cell) == source.get("target_role", source["role"])
        and _span(cell, "rowspan") == source["rowspan"]
        and _span(cell, "colspan") == source["colspan"]
        and (source.get("target_role", source["role"]) != "th" or _scope(cell, source.get("target_scope")))
        and (not source.get("layout") or
             _normalize_cell(source["text"]) == _normalize_cell(_cell_text(cell)))
        for source, cell in pairs
    )
    return result


def _visual(binding, members):
    if binding is None:
        return {}
    path, node = binding
    for item in node.iter():
        if _tag(item) == "img" and (src := item.get("src")):
            target = _target(path, src)
            if target is not None and target[0] in members:
                return {"asset_presence": True}
    return {}


def _explicit_table_rows(tables, editorial):
    targets = set(editorial.get("target_order", []))
    anchors = Counter(anchor["id"] for anchor in editorial.get("anchors", []))
    row_ids = {
        anchor["id"] for anchor in editorial.get("anchors", [])
        if anchor.get("kind") == "table row"
    }
    routed = set()
    for table in tables:
        spans = table.get("row_span_ids", [])
        if not isinstance(spans, list):
            raise ValueError("Expected a list of table row_span_ids")
        for span in spans:
            if (not isinstance(span, str) or not span or span not in targets
                    or anchors[span] != 1 or span not in row_ids):
                raise ValueError("Table row_span_ids must identify unique editorial table-row targets")
            if span in routed:
                raise ValueError("Duplicate table row_span_ids claim")
            routed.add(span)
    return routed


def evidence_axes(evidence, epub, math_result=None, side="candidate"):
    """Score source-routed content with a previously verified evidence object."""
    if side not in {"baseline", "candidate"}:
        raise ValueError("Invalid math result side")
    if evidence is None:
        evidence = {}
    display = [r for r in evidence.get("math_obligations", []) if r["kind"] == "disp-formula"]
    visuals = evidence.get("visual_obligations", [])
    tables = [r for r in visuals if r.get("kind") in _TABLE_KINDS]
    figures = [r for r in visuals if r.get("kind") not in _TABLE_KINDS]
    editorial = evidence.get("editorial", {})
    table_paths = [r["jats"] + "/" for r in tables if r.get("rows") and r.get("jats")]
    routed = {r.get("reference_span") for r in display} | {
        anchor["id"] for anchor in editorial.get("anchors", [])
        if anchor.get("kind") == "table row" and anchor.get("jats", "").startswith(tuple(table_paths))
    }
    routed.update(_explicit_table_rows(tables, editorial))
    excluded = [target for target in editorial.get("target_order", []) if target in routed]
    math_rows, representations = _math_rows(display, evidence, epub, math_result, side)
    bindings, members, has_native_table = {}, set(), None
    if epub is not None and visuals:
        with ZipFile(epub) as archive:
            members = set(archive.namelist())
            bindings, has_native_table = _bindings(archive, visuals)
    return {
        "excluded_ids": excluded,
        "math": {**_summary(math_rows, AXES), "representation": dict(+representations)},
        "tables": _summary([_table(row, bindings.get(row.get("id")), has_native_table)
                            for row in tables], _TABLE_AXES),
        "visual": _summary([_visual(bindings.get(row.get("id")), members) for row in figures],
                           _VISUAL_AXES),
    }
