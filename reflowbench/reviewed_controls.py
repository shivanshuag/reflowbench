"""Historical controls on existing manually corrected reference graphs."""

from collections import defaultdict
from html import escape
import json
import unicodedata

from . import semantic_score
from .reflow_controls import content_counts, render_intervals, score_placements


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
