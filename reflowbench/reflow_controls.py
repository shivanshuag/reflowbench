"""Exercise the reflow scorers against paired EPUBs."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from html import escape
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from . import layer_content, layer_objects, semantic_score
from .epub import _hidden, _row_cells, _tag, _value
from .fixtures import _write_epub
from .inline_math import BARRIER, UnsupportedMath, _Opaque, _epub_bodies, _math, _stream
from .math_quality import AXES, _measure, compare
from .structure_check import _caption_matches, evaluate


def compact(text):
    return "".join(char for char in unicodedata.normalize("NFC", text) if not char.isspace())


def interval(node):
    return node.get("cell", node)["offset"], node.get("cell", node)["end"]


def math_axes(tokens, source):
    expected = ET.fromstring(source["mathml"])
    try:
        glyphs = _math(expected, strict=True)
    except UnsupportedMath:
        glyphs = None
    row = {"axes": dict.fromkeys(AXES)}
    _measure(row, tokens, glyphs, expected, objective=True)
    axes = row["axes"]
    if len(tokens) == 1 and isinstance(tokens[0][0], _Opaque):
        try:
            actual_glyphs = _math(tokens[0][0].node, strict=True)
        except UnsupportedMath:
            actual_glyphs = None
        if glyphs and actual_glyphs:
            axes["coverage"] = [char for char, _ in actual_glyphs] == [char for char, _ in glyphs]
            axes["structure"] = actual_glyphs == glyphs
        elif axes["structure"] is None and tokens[0][0].node.tag == expected.tag:
            # Complex native trees may require an explicit equivalence review.
            return axes
    elif row.get("dom_text_present"):
        if glyphs:
            axes["coverage"] = bool(axes["coverage"])
            axes["structure"] = bool(axes["structure"])
    elif not tokens:
        axes["coverage"] = axes["structure"] = False
    return axes


def align_slots(text, equations, element):
    """Resolve constrained gaps while preserving source span and DOM positions."""
    stream = [(char, roles) for char, roles in _stream(element, identify=True) if not char.isspace() and not (isinstance(char, _Opaque) and _tag(char.node) == "br")]
    observed = "".join(char for char, _ in stream)
    pieces = []
    cursor = 0
    for equation in equations:
        start, end = interval(equation)
        pieces.append(compact(text[cursor:start]))
        cursor = end
    pieces.append(compact(text[cursor:]))

    @lru_cache(maxsize=None)
    def match(slot, cursor):
        piece = pieces[slot]
        if not observed.startswith(piece, cursor):
            return -1, ()
        cursor += len(piece)
        if slot == len(equations):
            return (0, ((),)) if cursor == len(stream) else (-1, ())
        length = len(compact(equations[slot]["text"]))
        best, paths = -1, []
        for stop in range(cursor, min(len(stream), cursor + max(16, length * 2)) + 1):
            if not observed.startswith(pieces[slot + 1], stop):
                continue
            if any(char == BARRIER and not isinstance(char, _Opaque) for char, _ in stream[cursor:stop]):
                continue
            score, tails = match(slot + 1, stop)
            if score < 0:
                continue
            axes = math_axes(stream[cursor:stop], equations[slot])
            score += 2 * int(axes["structure"] is True) + int(axes["coverage"] is True)
            if score > best:
                best, paths = score, []
            if score == best:
                paths.extend(((cursor, stop), *tail) for tail in tails)
                paths = paths[:2]
        return best, tuple(paths)

    _, paths = match(0, 0)
    if len(paths) != 1:
        return None
    results = []
    for equation, (start, end) in zip(equations, paths[0]):
        axes = math_axes(stream[start:end], equation)
        results.append({"placement": bool(end > start), **{key: axes[key] for key in ("coverage", "structure")}})
    return results


def table_identity_text(text):
    return compact(text).translate(str.maketrans({"–": "−", "—": "−", "-": "−"}))


def locate_table(anchor, nodes, roots, parents, unique_cells):
    """Match a table with intact row/column spans and grounded identity."""
    source = anchor["rows"]
    shape = [[(str(cell["rowspan"]), str(cell["colspan"])) for cell in row] for row in source]
    exact, supported = [], []
    for table in roots["table"]:
        rows = list(_row_cells(table))
        if [[(cell.get("rowspan", "1"), cell.get("colspan", "1")) for cell in row]
             for row in rows] != shape:
            continue
        neighbors = [child for child in table if _tag(child) == "caption"]
        parent = parents.get(table)
        if parent is not None:
            siblings = [node for node in parent if not _hidden(node)]
            position = siblings.index(table)
            neighbors.extend(node for node in siblings[max(0, position - 1):position + 2]
                             if _tag(node) in {"p", "figcaption"})
        owners = {node["id"] for node in nodes.values() if node["kind"] == "table"
                  and any(_caption_matches({"caption": nodes[key]["text"]}, _value(child))
                          for key in node.get("captions", []) for child in neighbors)}
        actual = [[table_identity_text(_value(cell)) for cell in row] for row in rows]
        other_hits = Counter(unique_cells[key] for row in actual for key in set(row) if key in unique_cells)
        if owners - {anchor["id"]} or any(key != anchor["id"] and count >= 2
                                         for key, count in other_hits.items()):
            continue
        if table.get("id") == anchor["id"] or anchor["id"] in owners:
            exact.append(rows)
            continue
        hits = {key for r, row in enumerate(source) for c, cell in enumerate(row)
                if (key := table_identity_text(cell["text"])) in unique_cells and key == actual[r][c]}
        if len(hits) >= 2:
            supported.append(rows)
    matches = exact or supported
    return matches[0] if len(matches) == 1 else None


def score_placements(epub_path, effective_graph):
    """Score effective inline spans against exact prose/caption or table-cell locations."""
    nodes = {row["id"]: row for row in effective_graph["nodes"]}
    grouped = defaultdict(list)
    for node in nodes.values():
        if node["kind"] == "inline-math" and {"offset", "end"} <= node.keys() and node.get("mathml") and node.get("anchor") in nodes:
            cell = node.get("cell")
            grouped[(node["anchor"], None if cell is None else (cell["row"], cell["col"]))].append(node)
    if not grouped:
        return {}
    bodies = [body for _, body in _epub_bodies(epub_path)]
    roots, parents = defaultdict(list), {}

    def index(element):
        if not _hidden(element):
            roots[_tag(element)].append(element)
            for child in element:
                parents[child] = element
                index(child)

    for body in bodies:
        index(body)
    source_cells = defaultdict(list)
    for node in nodes.values():
        if node["kind"] == "table":
            for row in node.get("rows", []):
                if isinstance(row, list):
                    for cell in row:
                        if isinstance(cell, dict) and isinstance(cell.get("text"), str):
                            source_cells[table_identity_text(cell["text"])].append(node["id"])
    unique_cells = {text: owners[0] for text, owners in source_cells.items()
                    if len(owners) == 1 and len(text) >= 3}

    @lru_cache(maxsize=None)
    def table_rows(anchor_id):
        return locate_table(nodes[anchor_id], nodes, roots, parents, unique_cells)

    results = {}
    for (anchor_id, cell), equations in grouped.items():
        anchor = nodes[anchor_id]
        equations.sort(key=interval)
        if cell is None:
            title = anchor.get("text", "")
            tags = ("caption", "figcaption", "p") if anchor["kind"] == "caption" else ("p", "li", "blockquote")
            candidates = [element for tag in tags for element in roots[tag]]
        else:
            row, col = cell
            title = anchor["rows"][row][col]["text"]
            rows = table_rows(anchor_id)
            candidates = [rows[row][col]] if rows is not None else []
        matches = [matched for element in candidates if (matched := align_slots(title, equations, element)) is not None]
        fallback = {"placement": None, "coverage": None, "structure": None}
        if not matches and cell is not None and candidates:
            fallback = dict.fromkeys(fallback, False)
        for index, equation in enumerate(equations):
            results[equation["id"]] = matches[0][index] if len(matches) == 1 else fallback.copy()
    return results


PAGE = '<h1 id="title">Field notes</h1>'
GATE = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24">'
        '<path d="M3 3v18m6-18v18m6-18v18m6-18v18" stroke="black"/></svg>')
MATH = '<math xmlns="http://www.w3.org/1998/Math/MathML">{}</math>'


def write_epub(path, html):
    _write_epub(path, ("reflow-controls", None, ["en"], None, "ltr", None, [("title", "Field notes")]))
    with ZipFile(path) as archive:
        members = [(entry, archive.read(entry)) for entry in archive.infolist()]
    with ZipFile(path, "w") as archive:
        for entry, data in members:
            if entry.filename == "content.xhtml":
                data = data.decode().replace(PAGE, html).replace("<body>", '<body id="body">').encode()
            elif entry.filename == "nav.xhtml" and 'id="title"' not in html:
                data = data.replace(b'#title"', b'#body"')
            elif entry.filename == "book.opf":
                if "http://www.w3.org/1998/Math/MathML" in html:
                    data = data.replace(b'href="content.xhtml"', b'href="content.xhtml" properties="mathml"')
                if 'src="gate.svg"' in html:
                    data = data.replace(b'</manifest>', b'<item id="gate" href="gate.svg" media-type="image/svg+xml"/></manifest>')
            archive.writestr(entry, data)
        if 'src="gate.svg"' in html:
            archive.writestr("gate.svg", GATE)


def content_counts(path, nodes):
    policies = {row["id"]: {"occurrences": 1, "severity": "major",
                            "transforms": ["unicode-normalization"], "representations": ["text"]}
                for row in nodes}
    rows, exclusions, unavailable = layer_content.obligations({"nodes": nodes}, policies)
    if unavailable or len(rows) != len(nodes):
        raise ValueError("Control requested unsupported text")
    counts = layer_content.score_epub(path, rows, exclusions)["licensed"]["by_severity"]["major"]
    return [counts[key] for key in ("matched", "missing", "surplus_candidates")]


def run_controls(root: Path | None = None):
    """Run paired synthetic controls and optional private corrected-graph controls."""
    checks = []
    with TemporaryDirectory() as folder:
        valid = Path(folder) / "valid.epub"
        damaged = Path(folder) / "damaged.epub"

        def pair(name, positive, negative, score, expected, *, local=False):
            write_epub(valid, positive)
            write_epub(damaged, negative)
            results = [score(path) for path in (valid, damaged)]
            checks.append({"name": name, "evidence": "corrected" if local else "synthetic",
                           "observed": results, "expected": expected, "passed": results == expected})

        def paragraph(identifier, text):
            return {"id": identifier, "kind": "paragraph", "text": text}

        one = paragraph("first", "Surveyors inspected the northern channel before the flood.")
        two = paragraph("second", "Engineers recorded the height of the eastern diversion gate.")
        three = paragraph("third", "Residents received the bulletin with the safety instructions.")
        note = {"id": "note", "kind": "note", "text": "Inspect the downstream valves.",
                "label": "1", "marker": "ref", "placements": ["after-paragraph", "book-end"]}
        marker = {"id": "ref", "kind": "noteref", "text": "1", "anchor": "first", "target": "note"}
        heading = {"id": "title", "kind": "heading", "text": "Field notes", "level": 1,
                   "parent": None, "toc": True}
        graph = {"id": "synthetic", "nodes": [heading, one, two, three, note, marker],
                 "order": [["first", "second"], ["first", "third"]]}
        first = f'<p>{one["text"]}<a id="ref" href="#note" role="doc-noteref">1</a></p>'
        end = f'<aside id="note" role="doc-footnote">{note["text"]} <a href="#ref" role="doc-backlink">↩</a></aside>'
        second, third = (f'<p>{row["text"]}</p>' for row in (two, three))
        start = PAGE + first
        full = start + third + second + end

        def semantics(key, axis=None):
            def score(path):
                result = semantic_score.score_epub(path, graph)[key]
                return (result[axis] if axis else result)["matched"]
            return score

        pair("relocated note and broken backlink", start + end + second + third,
             full.replace('href="#ref"', 'href="#missing"'), semantics("notes", "round_trip"), [1, 0])
        pair("book-end note and missing body", full, full.replace(end, ""),
             semantics("notes", "body_text"), [1, 0])
        pair("flexible order and true inversion", full, PAGE + second + first + third + end,
             semantics("main_order"), [2, 1])
        pair("heading demotion", full, full.replace(PAGE, '<p id="title">Field notes</p>'),
             semantics("headings", "levels"), [1, 0])

        repeated = [paragraph("first", "Return to the harbor."), paragraph("second", "Return to the harbor.")]
        refrain = "<p>Return to the harbor.</p>"
        pair("genuine repeats and extra copy", refrain * 2, refrain * 3,
             lambda path: content_counts(path, repeated), [[2, 0, 0], [2, 0, 1]])
        pair("genuine repeats and omitted copy", refrain * 2, refrain,
             lambda path: content_counts(path, repeated), [[2, 0, 0], [1, 1, 0]])
        bilingual = [paragraph("fr", "Le café est fermé."), paragraph("ar", "كِتاب")]
        positive = '<p lang="fr">Le café est fermé.</p><p lang="ar" dir="rtl">كِتاب</p>'
        pair("bilingual normalization and accent loss", positive, positive.replace("café", "cafe"),
             lambda path: content_counts(path, bilingual), [[2, 0, 0], [1, 1, 0]])

        figure = '<figure id="f"><img src="gate.svg" alt="Gate bars"/><figcaption>Gate detail.</figcaption></figure>'
        figref = {"sections": [], "tables": [], "figures": [
            {"id": "f", "node": 1, "tag": "fig", "label": "", "caption": "Gate detail."}]}

        def structure_outcome(path, evidence, check):
            return [row["status"] for row in evaluate(path, evidence)["details"] if row["check"] == check]

        pair("figure and caption association", figure + "<p>Gate overview.</p>",
             figure.replace("Gate detail.", "Gate overview.") + "<p>Gate detail.</p>",
             lambda path: structure_outcome(path, figref, "figure_caption"), [["pass"], ["fail"]])
        other = figure.replace('id="f"', 'id="other"').replace("Gate detail.", "Gate overview.")
        source = paragraph("call", "The maintenance report includes Figure 1 for reference.")
        call_graph = {"nodes": [source, {"id": "f", "kind": "figure", "text": "Gate detail."},
                                {"id": "other", "kind": "figure", "text": "Gate overview."}]}
        relation = {"kind": "figure-callout", "source": "call", "target": "f", "label": "Figure 1"}
        call = '<p>The maintenance report includes <a href="#f">Figure 1</a> for reference.</p>'

        def callout_scores(path):
            axes = layer_objects.score_callouts(path, call_graph, [relation])["dimensions"]
            return [axes[key]["pass"] for key in layer_objects.CALL_AXES]

        pair("intact callout to the wrong figure", call + figure + other,
             call.replace('href="#f"', 'href="#other"') + figure + other,
             callout_scores, [[1, 1, 1], [1, 1, 0]])
        table = '<table id="t"><tr><td>31</td><td>42</td></tr></table>'
        tabref = {"sections": [], "figures": [], "tables": [
            {"id": "t", "node": 1, "tag": "table", "wrapper": None, "rows": [
                {"group": "tbody", "cells": [{"text": value, "tag": "td", "rowspan": "1",
                                             "colspan": "1", "scope": None, "headers": []}
                                            for value in ("31", "42")]}]}]}
        pair("table cell order", table, table.replace("31</td><td>42", "42</td><td>31"),
             lambda path: structure_outcome(path, tabref, "table_cell"), [["pass", "pass"], ["fail", "fail"]])

        formula = MATH.format("<msub><mi>x</mi><mn>2</mn></msub><mo>−</mo><mn>1</mn>")
        prefix, suffix = "The experiment record shows ", " while comparison x₂−1 occurs in a quote."
        literal = "x₂−1"
        source = paragraph("formula-anchor", prefix + literal + suffix)
        equation = {"id": "formula", "kind": "inline-math", "anchor": source["id"], "text": literal,
                    "offset": len(prefix), "end": len(prefix) + len(literal), "mathml": formula}
        formgraph = {"nodes": [source, equation]}
        styled = "<i>x</i><sub>2</sub>−1"
        good = f"<p>{prefix}{styled}{suffix}</p>"
        native = f"<p>{prefix}{formula}{suffix}</p>"

        def axes(path, graph=formgraph, key="formula"):
            result = score_placements(path, graph)[key]
            return [result[name] for name in ("placement", "coverage", "structure")]

        pair("equivalent math and operator loss", good, good.replace("−1", "1", 1),
             axes, [[True, True, True], [True, False, False]])
        pair("native math and shifted index", native, native.replace("msub", "msup"),
             axes, [[True, True, True], [True, True, False]])
        pair("correct offset and identical formula elsewhere", native, native.replace(formula, ""),
             axes, [[True, True, True], [False, False, False]])

        pair("inline markup and word wrap", good.replace("experiment", "ex<em>peri</em><br/>ment"),
             good.replace('shows <i>x</i>', 'shows <i>y</i>'), axes,
             [[True, True, True], [True, False, False]])

        jats = Path(folder) / "source.xml"
        jats.write_text(f"<article><body><p>{prefix}<inline-formula>{formula}</inline-formula>"
                        f"{suffix}</p></body></article>")

        def jats_axes(path):
            result = compare(jats, path, path, objective=True)["formulas"][0]["candidate"]["axes"]
            return [result[key] for key in ("coverage", "structure", "selectable_text")]

        pair("JATS math semantics and operator loss", good, good.replace("−1", "1", 1),
             jats_axes, [[True, True, True], [None, None, False]])

        if root is not None:
            corrected_controls(root, pair)
    return {"version": 1, "passed": all(row["passed"] for row in checks), "checks": checks}


def corrected_controls(root, pair):
    subjects = ("civic-qld-banana", "civic-wmde-cc-guide", "hal-licenses-slides-fr",
                "plos-one-0337884", "sbc-0087-ar-en")
    for doc in subjects:
        graph = json.loads((root / "effective" / f"{doc}.json").read_text())
        excluded = {row.get("anchor") for row in graph["nodes"] if row["kind"] == "inline-math"}
        prose = next(row for row in graph["nodes"] if row["kind"] == "paragraph" and row["id"] not in excluded)
        pair(f"{doc} corrected prose coverage", f'<p>{escape(prose["text"])}</p>', "",
             lambda path: content_counts(path, [prose]), [[1, 0, 0], [0, 1, 0]], local=True)
        if doc == "plos-one-0337884":
            corrected_math_controls(graph, pair)
        elif doc == "civic-wmde-cc-guide":
            corrected_note_controls(graph, pair)
        elif doc == "sbc-0087-ar-en":
            corrected_bilingual_controls(graph, pair)


def render_intervals(text, rows, *, omit=None):
    runs, cursor = [], 0
    for equation in sorted(rows, key=interval):
        start, end = interval(equation)
        runs.append(escape(text[cursor:start]))
        if equation["id"] != omit:
            runs.append(equation["mathml"])
        cursor = end
    runs.append(escape(text[cursor:]))
    return "".join(runs)


def corrected_math_controls(graph, pair):
    nodes = {row["id"]: row for row in graph["nodes"]}
    equations = [row for row in nodes.values() if row["kind"] == "inline-math"]
    single = nodes["pone.0337884.e010"]
    old_offset = single["element_review"]["original_fields"]["offset"]
    if old_offset == single["offset"]:
        raise ValueError("Control requires an independently corrected offset")
    anchor = nodes[single["anchor"]]
    in_prose = [row for row in equations if row["anchor"] == anchor["id"]]
    positive = "<p>" + render_intervals(anchor["text"], in_prose) + "</p>"
    negative = "<p>" + render_intervals(anchor["text"], in_prose, omit=single["id"]) + "</p>"

    def score_one(path, selected):
        result = score_placements(path, graph)[selected]
        return [result[key] for key in ("placement", "coverage", "structure")]

    pair("corrected PLOS single glyph at prose offset", positive, negative,
         lambda path: score_one(path, single["id"]),
         [[True, True, True], [False, False, False]], local=True)

    old = dict(single, offset=old_offset, end=old_offset + single["end"] - single["offset"])
    stale = {"nodes": [old if node["id"] == single["id"] else node for node in graph["nodes"]]}

    def compare_offsets(path):
        expected = score_placements(path, graph)[single["id"]]["structure"]
        stale_score = score_placements(path, stale)[single["id"]]["structure"]
        return [expected, stale_score]

    pair("corrected PLOS offset against legacy offset", positive, negative, compare_offsets,
         [[True, None], [False, None]], local=True)

    repeated = nodes["pone.0337884.e075"]
    table = nodes[repeated["anchor"]]
    in_cells = defaultdict(list)
    for row in equations:
        if row["anchor"] == table["id"] and row.get("cell"):
            cell = row["cell"]
            in_cells[cell["row"], cell["col"]].append(row)

    def render_table(omit=None, alternate=False, swap=False, anchors_only=False):
        identifier = "new-table-id" if alternate else table["id"]
        rows = [f'<table id="{escape(identifier)}">']
        for r, cells in enumerate(table["rows"]):
            rows.append("<tr>")
            for c, cell in enumerate(cells):
                tag = "td" if cell["role"] == "cell" else "th"
                row = ({1: 2, 2: 1}.get(r, r) if swap and c == 0 else r)
                text = render_intervals(table["rows"][row][c]["text"], in_cells[row, c], omit=omit)
                rows.append(f"<{tag}>{text}</{tag}>")
            rows.append("</tr>")
        html = "".join([*rows, "</table>"])
        if alternate and not anchors_only:
            caption = nodes[table["captions"][0]]["text"]
            return f"<figure><figcaption>{escape(caption)}</figcaption>{html}</figure>"
        return html

    pair("corrected PLOS repeated glyphs at exact table cell", render_table(alternate=True),
         render_table(repeated["id"], alternate=True),
         lambda path: score_one(path, repeated["id"]),
         [[True, True, True], [False, False, False]], local=True)

    table_with_caption = render_table(alternate=True)
    pair("corrected PLOS math in swapped cells", table_with_caption, render_table(alternate=True, swap=True),
         lambda path: score_one(path, "pone.0337884.e071"),
         [[True, True, True], [True, False, False]], local=True)
    unlabelled = render_table(alternate=True, anchors_only=True)
    pair("corrected PLOS unlabelled distinct table and ambiguous duplicates", unlabelled,
         unlabelled + unlabelled.replace('id="new-table-id"', 'id="other-table-id"'),
         lambda path: score_one(path, repeated["id"]),
         [[True, True, True], [None, None, None]], local=True)



def corrected_note_controls(graph, pair):
    nodes = {row["id"]: row for row in graph["nodes"]}
    marker = nodes["noteref-1"]
    note = nodes[marker["target"]]
    anchor = nodes[marker["anchor"]]
    text, offset = anchor["text"], marker["offset"]
    reference = '<a id="ref" role="doc-noteref" href="#note">' + escape(marker["text"]) + "</a>"
    paragraph = "<p>" + escape(text[:offset]) + reference + escape(text[offset:]) + "</p>"
    after = "<p>The catalog remains available for readers to consult.</p>"
    body = '<aside id="note" role="doc-footnote">' + escape(note["text"]) + (
        ' <a href="#ref" role="doc-backlink">↩</a></aside>')
    shortened = body.replace(escape(note["text"]), escape(note["text"].rsplit(" ", 7)[0]))

    def score(path):
        notes = semantic_score.score_epub(path, graph)["notes"]
        return [notes[metric]["matched"] for metric in ("body_text", "round_trip", "placement")]

    pair("corrected German relocated full note and lost clause", paragraph + after + body,
         paragraph + after + shortened, score, [[1, 1, 1], [0, 0, 0]], local=True)


def corrected_bilingual_controls(graph, pair):
    nodes = {row["id"]: row for row in graph["nodes"]}
    arabic, english = (nodes[key] for key in ("p002-r002", "p002-r004"))
    text = arabic["text"]
    mark = next(i for i, char in enumerate(text) if unicodedata.category(char) == "Mn")
    tail = f'<p lang="en">{escape(english["text"])}</p>'
    good = f'<p lang="ar" dir="rtl">{escape(text)}</p>' + tail
    bad = f'<p lang="ar" dir="rtl">{escape(text[:mark] + text[mark + 1:])}</p>' + tail
    pair("corrected bilingual vowel loss", good, bad,
         lambda path: content_counts(path, [arabic, english]), [[2, 0, 0], [1, 1, 0]], local=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    result = run_controls(args.root)
    report = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(report)
    else:
        print(report, end="")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
