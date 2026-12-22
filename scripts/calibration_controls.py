"""Check the scoring ceiling on source-derived XHTML and deliberate damage."""

from collections import defaultdict
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from reflowbench import object_calibration
from reflowbench.reflow_controls import render_intervals, score_placements, write_epub


MATH_AXES = ("placement", "coverage", "structure")


def joint_math_verdict(slot):
    values = tuple(slot.get(axis) for axis in MATH_AXES)
    if any(value is False for value in values):
        return False
    if all(value is True for value in values):
        return True
    return None


def math_surface(graph, *, damaged=False):
    """Emit every reviewed inline span in its own source paragraph, caption or table."""
    slots = defaultdict(list)
    for item in graph["nodes"]:
        if item["kind"] != "inline-math":
            continue
        cell = item.get("cell", {})
        key = (item["anchor"], cell.get("row"), cell.get("col"))
        if damaged:
            item = dict(item, mathml='<math xmlns="http://www.w3.org/1998/Math/MathML"><mn>987654321</mn></math>')
        slots[key].append(item)

    def content(node, row=None, col=None):
        text = node["text"] if row is None else node["rows"][row][col]["text"]
        return render_intervals(text, slots[node["id"], row, col])

    nodes = {node["id"]: node for node in graph["nodes"]}
    attached = {key for node in nodes.values() if node["kind"] == "table"
                for key in node.get("captions", ())}
    for key, node in nodes.items():
        if key in attached:
            continue
        if node["kind"] in {"paragraph", "caption"}:
            yield f"<p>{content(node)}</p>"
        if node["kind"] != "table" or not all(isinstance(row, list) for row in node["rows"]):
            continue
        yield f'<table id="{escape(key)}">'
        for caption in node.get("captions", ()):
            yield f"<caption>{content(nodes[caption])}</caption>"
        for r, row in enumerate(node["rows"]):
            yield "<tr>"
            for c, cell in enumerate(row):
                tag = "td" if cell["role"] == "cell" else "th"
                spans = f'rowspan="{cell.get("rowspan", 1)}" colspan="{cell.get("colspan", 1)}"'
                yield f"<{tag} {spans}>{content(node, r, c)}</{tag}>"
            yield "</tr>"
        yield "</table>"


def math_control(graph):
    result = {}
    with TemporaryDirectory() as folder:
        path = Path(folder) / "control.epub"
        for label in ("intact", "substituted"):
            write_epub(path, "".join(math_surface(graph, damaged=label == "substituted")))
            slots = score_placements(path, graph, objective=True)
            expected = {n["id"] for n in graph["nodes"] if n["kind"] == "inline-math"}
            if slots.keys() != expected:
                raise ValueError("Control omitted an inline equation")
            verdicts = [joint_math_verdict(slot) for slot in slots.values()]
            result[label] = {
                "expected": len(expected),
                "unassessed": verdicts.count(None),
                "passed": verdicts.count(True),
                "failed": verdicts.count(False),
                "tables": object_calibration.score(path, graph)["tables"],
            }
    return result
