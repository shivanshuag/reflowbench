"""Render a stacked bar chart for the shared-document scores in a fresh25 report."""

import argparse
from html import escape
import json
from pathlib import Path


METRICS = (
    ("prose", "PDF-attested prose"),
    ("flow", "Reading flow"),
    ("inline_math_joint", "Strict inline math"),
)
OUTCOMES = (
    ("passed", "Passed", "#176765"),
    ("failed", "Failed", "#a83f23"),
    ("unknown", "Unknown", "#8692a2"),
)
TOOL_LABELS = {"calibre": "Calibre", "pymupdf": "PyMuPDF", "vermicell": "Vermicell"}
BAR_X, BAR_WIDTH = 175, 415
COUNT_X = (665, 805, 945)


def metric_counts(data):
    counts = tuple(data[key] for key, _, _ in OUTCOMES)
    if any(type(count) is not int or count < 0 for count in counts) or sum(counts) != data["expected"]:
        raise ValueError("Outcome counts must be nonnegative integers and sum to the expected count")
    return counts


def rect(x, y, width, height, fill):
    return f'<rect x="{x:g}" y="{y:g}" width="{width:g}" height="{height:g}" fill="{fill}"/>'


def label(x, y, content, attributes=""):
    return f'<text x="{x:g}" y="{y:g}" {attributes}>{escape(content)}</text>'


def segment(x, y, width, height, outcome, fill):
    elements = [rect(x, y, width, height, fill)]
    if outcome == "failed":
        for step in range(2, int(width) - 2, 6):
            elements.append(f'<path d="M{x + step:g} {y + height:g}l3 {-height:g}"'
                            ' stroke="#ffe1cb" stroke-opacity=".65"/>')
    elif outcome == "unknown":
        for step in range(3, int(width) - 2, 5):
            elements.append(f'<circle cx="{x + step:g}" cy="{y + height / 2:g}" r="1" fill="#263548"/>')
    return elements


def render(report):
    common = report["common_scored"]
    tools = common["tools"]
    if not tools:
        raise ValueError("The common scored report requires at least one tool")
    order = sorted(tools, key=lambda tool: TOOL_LABELS.get(tool, tool).casefold())
    group_height = 44 + 34 * len(order)
    height = 167 + len(METRICS) * group_height + 46
    documents = len(common["ids"])
    subtitle = f"{documents:,} shared documents · Each bar includes all obligations, including unknowns."
    body = [
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        label(33, 49, "Reflow outcomes on shared documents", 'font-size="29" font-weight="700"'),
        label(34, 78, subtitle, 'font-size="15" fill="#475467"'),
        label(BAR_X, 120, "Share of obligations", 'font-weight="600"'),
    ]
    for x, (outcome, title, fill) in zip(COUNT_X, OUTCOMES, strict=True):
        body.extend(segment(x - 29, 105, 13, 13, outcome, fill))
        body.append(label(x - 10, 117, title, 'font-size="14" font-weight="600"'))
    for percent in (0, 25, 50, 75, 100):
        x = BAR_X + BAR_WIDTH * percent / 100
        body.append(label(x, 147, f"{percent}%", 'font-size="12" text-anchor="middle" fill="#475467"'))
    description = [subtitle]
    for index, (metric, title) in enumerate(METRICS):
        top = 167 + index * group_height
        body.append(rect(24, top, 1002, group_height - 10, "#f3f5f7"))
        body.append(label(35, top + 25, title, 'font-size="17" font-weight="700"'))
        for row, tool in enumerate(order):
            y = top + 41 + 34 * row
            tool_name = TOOL_LABELS.get(tool, tool)
            counts = metric_counts(tools[tool]["scores"][metric])
            total = sum(counts)
            body.append(label(36, y + 14, tool_name, 'font-size="15"'))
            body.append(rect(BAR_X, y, BAR_WIDTH, 16, "#e1e5ea"))
            cumulative = 0
            terms = []
            for x, count, (status, outcome, fill) in zip(COUNT_X, counts, OUTCOMES, strict=True):
                if total and count:
                    start = BAR_X + BAR_WIDTH * cumulative / total
                    width = BAR_WIDTH * count / total
                    body.extend(segment(start, y, width, 16, status, fill))
                cumulative += count
                share = f"{count / total:.1%}" if total else "—"
                body.append(label(x, y + 14, f"{count:,} · {share}", 'font-size="14" text-anchor="middle"'))
                terms.append(f"{count:,} {outcome.lower()} ({share})")
            if not total:
                body.append(label(BAR_X + BAR_WIDTH / 2, y + 13, "No obligations",
                                  'font-size="12" text-anchor="middle" fill="#475467"'))
            description.append(f"{title}, {tool_name}, " + ", ".join(terms) + ".")
    body.append(label(35, height - 18, "Each outcome shows a count and its share of the metric total.",
                      'font-size="13" fill="#475467"'))
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1050 {height}" width="1050" height="{height}"'
        ' role="img" aria-labelledby="title description">',
        '<title id="title">Reflow outcomes on shared documents</title>',
        '<desc id="description">' + escape(" ".join(description)) + '</desc>',
        '<g font-family="system-ui, sans-serif" fill="#162232" aria-hidden="true">',
        *body,
        '</g>',
        '</svg>',
        '',
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    svg = render(json.loads(args.report.read_text(encoding="utf-8")))
    with args.out.open("x", encoding="utf-8") as stream:
        stream.write(svg)


if __name__ == "__main__":
    main()
