"""Freeze source-backed obligations and score the prospective 20-document cohort."""

import argparse
import json
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import re
import unicodedata
from urllib.parse import urljoin
from xml.etree import ElementTree as ET

import pymupdf

from reflowbench.epub import _label
from reflowbench.placement_math import _native
from reflowbench.reading_flow import score_flow
from reflowbench.reading_text import score_text
from reflowbench.reflow_controls import score_placements
from scripts.calibration_controls import MATH_AXES, joint_math_verdict
from scripts.matrix_run import artifact, ledger
from scripts.paper_reference import formula, local_name
from scripts.reading_pilot import counts
from scripts.reviewed_comparison import digest, read_json, require, write_new

SELECTION_PIN = "1bbfb10249faeed82b259a84f4384cba8ee187378601f3f09ae8745b4592dad1"
TOOLS = ("calibre", "vermicell", "pymupdf")
PROSE_MARKUP = {"p", "bold", "italic", "underline", "monospace", "xref", "ext-link",
                "sub", "sup", "named-content", "inline-formula"}
LINE_HYPHEN = re.compile(r"(?<=\w)-[ \t]*\n[ \t]*(?=\w)")
PDF_SPACE = re.compile(r"\s+")


class StoryPages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = set()
        self.pages = {}
        self.page = None
        self.language = None
        self.heading = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "href" in attrs:
            self.links.add(attrs["href"])
        if tag == "div":
            if match := re.fullmatch(r"text(\d+)", attrs.get("id", "")):
                self.page = int(match[1])
                self.pages[self.page] = {}
            self.language = next((cls for cls in attrs.get("class", "").split()
                                  if cls in {"def", "l1"}), None)
        if tag in {"h3", "h4"} and self.page is not None and self.language:
            self.heading = []
        if tag == "br" and self.heading is not None:
            self.heading.append(" ")

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)

    def handle_endtag(self, tag):
        if tag in {"h3", "h4"} and self.heading is not None:
            require(self.language not in self.pages[self.page], "Duplicate story language block")
            self.pages[self.page][self.language] = _label("".join(self.heading))
            self.heading = None
        if tag == "div":
            self.language = None


def canonical(text):
    return PDF_SPACE.sub("", unicodedata.normalize("NFKC", text).replace("\u00ad", ""))


def story_reference(data, pdf_pages, source_url, pdf_url, primary):
    parser = StoryPages()
    parser.feed(data.decode("utf-8"))
    require(pdf_url in {urljoin(source_url, link) for link in parser.links},
            "Story publisher does not link the pinned PDF edition")
    pages = {page: pair for page, pair in parser.pages.items() if page > 1 and pair}
    require(set(pages) == set(range(2, 2 + len(pages)))
            and all(set(pair) == {"def", "l1"} and all(pair.values()) for pair in pages.values()),
            "Publisher story pages differ from PDF body page inventory")
    pdf_text = [canonical(text) for text in pdf_pages]
    shifts = range(len(pdf_pages) - len(pages) - 1)
    matches = {
        shift: sum(canonical(text) in pdf_text[page + shift - 1]
                   for page, pair in pages.items() for text in pair.values())
        for shift in shifts
    }
    require(matches, "Story lacks PDF body pages")
    winners = [shift for shift, count in matches.items() if count == max(matches.values())]
    require(len(winners) == 1 and matches[winners[0]] >= len(pages),
            "Publisher story pages could not be aligned to PDF")
    shift = winners[0]
    nodes = []
    evidence = Counter()
    evidence["pdf_body_page_offset"] = shift
    for page, pair in sorted(pages.items()):
        pdf = pdf_text[page + shift - 1]
        reversed_words = canonical(" ".join(
            " ".join(reversed(line.split())) for line in pdf_pages[page + shift - 1].splitlines()
        )) if primary == "ar" else ""
        english_confirmed = canonical(pair["l1"]) in pdf
        for key, language in (("def", primary), ("l1", "en")):
            text = pair[key]
            normalized = canonical(text)
            if normalized in pdf or normalized in reversed_words:
                basis = "pdf_text"
            elif language in {"ar", "bn"} and english_confirmed:
                basis = "linked_edition_page"
            else:
                evidence[f"{language}_excluded_unconfirmed"] += 1
                continue
            evidence[f"{language}_{basis}"] += 1
            nodes.append({"id": f"page-{page}-{language}", "kind": "paragraph", "text": text})
    return nodes, [], dict(evidence)


def article_paragraphs(parent):
    for node in parent:
        if local_name(node) == "sec":
            yield from article_paragraphs(node)
        elif local_name(node) == "p":
            yield node


def mixed_prose(paragraph):
    """Produce prose with formula markers and preserve editorial inline spacing."""
    equations = []
    require(not any("\ufffc" in text for text in paragraph.itertext()), "Unexpected formula marker")

    def collect(node):
        tag = local_name(node)
        if tag not in PROSE_MARKUP:
            raise ValueError("Unsupported JATS paragraph content")
        if tag == "inline-formula":
            math, text = formula(node)
            markup = ET.tostring(math, encoding="unicode")
            if not text or not _native(math):
                raise ValueError("Unsupported formula notation")
            equations.append((text, markup))
            return "\ufffc"
        return (node.text or "") + "".join(collect(child) + (child.tail or "") for child in node)

    return _label(collect(paragraph)), equations


def unique_formula_context(pdf, witnesses, equations):
    """Count matching openings with a bounded sequence of literal searches."""
    opening, *tails = witnesses
    start = pdf.find(opening)
    matches = 0
    while start >= 0:
        ends = {start + len(opening)}
        for tail, (flat, _) in zip(tails, equations):
            positions = set()
            limit = max(16, 2 * len(flat))
            for end in ends:
                stop = end + limit + len(tail)
                found = pdf.find(tail, end, stop)
                while found >= 0:
                    positions.add(found + len(tail))
                    found = pdf.find(tail, found + 1, stop)
            if not positions:
                break
            ends = positions
        else:
            matches += 1
            if matches > 1:
                return False
        start = pdf.find(opening, start + 1)
    return matches == 1


def article_reference(data, pdf_pages):
    body = ET.fromstring(data).find("body")
    require(body is not None, "Article has no JATS body")
    pdf_text = "\n".join(pdf_pages)
    pdf = canonical(pdf_text)
    joined = canonical(LINE_HYPHEN.sub("", pdf_text))
    prose, math_nodes = [], []
    evidence = Counter()
    for index, paragraph in enumerate(article_paragraphs(body), 1):
        evidence["body_paragraph_candidates"] += 1
        try:
            marked, equations = mixed_prose(paragraph)
        except ValueError:
            evidence["unsupported_body_paragraphs"] += 1
            continue
        identifier = f"paragraph-{index}"
        if not equations:
            text = canonical(marked)
            if len(text) >= 12 and (pdf.count(text) == 1 or joined.count(text) == 1):
                prose.append({"id": identifier, "kind": "paragraph", "text": marked})
                evidence["pdf_confirmed_paragraphs"] += 1
            continue
        parts = marked.split("\ufffc")
        witnesses = [canonical(part) for part in parts]
        if len(witnesses[0]) < 12 or len(witnesses[-1]) < 12:
            continue
        # Match entire surrounding prose, allowing the independently published
        # formula to be graphics or to have a different PDF extraction order.
        if not any(unique_formula_context(candidate, witnesses, equations) for candidate in (pdf, joined)):
            continue
        text = parts[0]
        for occurrence, ((flat, markup), tail) in enumerate(zip(equations, parts[1:]), 1):
            offset = len(text)
            text += flat
            math_nodes.append({"id": f"{identifier}-math-{occurrence}", "kind": "inline-math",
                               "anchor": identifier, "text": flat, "mathml": markup,
                               "offset": offset, "end": len(text)})
            text += tail
        math_nodes.append({"id": identifier, "kind": "paragraph", "text": text})
        evidence["pdf_context_confirmed_formulas"] += len(equations)
    return prose, math_nodes, dict(evidence)


def load_references(selection_path, root):
    data = selection_path.read_bytes()
    require(digest(data) == SELECTION_PIN, "Prospective selection SHA-256 differs")
    selection = read_json(data)
    rows = selection["documents"]
    ids = [row["id"] for row in rows]
    require(selection["version"] == 1 and len(set(ids)) == len(ids) == 20
            and sum(identifier.startswith("sbc-") for identifier in ids) == 10,
            "Invalid prospective cohort")
    references = {}
    for row in rows:
        identifier = row["id"]
        story = identifier.startswith("sbc-")
        pdf = (root / "pdfs" / f"{identifier}.pdf").read_bytes()
        suffix = "html" if story else "xml"
        source = (root / "sources" / f"{identifier}.{suffix}").read_bytes()
        require(digest(pdf) == row["pdf_sha256"] and digest(source) == row["source_sha256"],
                f"Pinned source differs for {identifier}")
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            pages = [page.get_text() for page in document]
        if story:
            primary = identifier.split("-")[-2]
            prose, math, evidence = story_reference(source, pages, row["source_url"], row["pdf_url"], primary)
        else:
            prose, math, evidence = article_reference(source, pages)
        require(prose, f"No prose obligations for {identifier}")
        references[identifier] = {"prose": prose, "math": math, "evidence": evidence}
    return rows, references


def report_references(rows, references):
    return {row["id"]: {
        "pdf_sha256": row["pdf_sha256"], "source_sha256": row["source_sha256"],
        "reference_sha256": digest(json.dumps(references[row["id"]], ensure_ascii=False,
                                              sort_keys=True).encode("utf-8")),
        "evidence": references[row["id"]]["evidence"],
        "prose": len(references[row["id"]]["prose"]),
        "inline_math": sum(node["kind"] == "inline-math" for node in references[row["id"]]["math"]),
    } for row in rows}


def order_edges(nodes):
    groups = {}
    for node in nodes:
        identifier = node["id"]
        group = identifier.rsplit("-", 1)[0] if identifier.startswith("page-") else identifier
        groups.setdefault(group, []).append(identifier)
    ordered = list(groups.values())
    return [(a, b) for first, second in zip(ordered, ordered[1:]) for a in first for b in second]


def assess(epub, reference):
    nodes = reference["prose"]
    graph = {"nodes": nodes, "order": order_edges(nodes)}
    policies = {node["id"]: {"occurrences": 1, "representations": ["text"], "severity": "major",
                             "transforms": []} for node in nodes}
    placements = score_placements(epub, {"nodes": reference["math"]}, objective=True)
    math_results = []
    for node in reference["math"]:
        if node["kind"] == "inline-math":
            result = placements.get(node["id"], {})
            math_results.append({**result, "joint": joint_math_verdict(result)})
    return {
        "text": counts(score_text(epub, graph, {"policies": policies}), "surplus_candidates"),
        "flow": counts(score_flow(epub, graph), "splits", "merges", "inversions"),
        **{f"inline_math_{axis}": counts({
            "expected": len(math_results),
            "passed": sum(row.get(axis) is True for row in math_results),
            "failed": sum(row.get(axis) is False for row in math_results),
            "unknown": sum(row.get(axis) is None for row in math_results),
        }) for axis in (*MATH_AXES, "joint")},
    }


def total(documents, tool):
    columns = {}
    for document in documents:
        for column, outcomes in document["tools"][tool].get("scores", {}).items():
            columns.setdefault(column, Counter()).update(outcomes)
    return {column: dict(outcomes) for column, outcomes in columns.items()}


def report(root, rows, references, proof):
    records = [{"id": row["id"], "sha256": {"pdf": row["pdf_sha256"]}} for row in rows]
    metadata, ledgers = {}, {}
    for tool in TOOLS:
        metadata[tool], ledgers[tool] = ledger(root / tool, tool, records)
    documents = []
    for row in rows:
        identifier = row["id"]
        tools = {}
        for tool in TOOLS:
            bound, _ = artifact(root / tool, identifier, ledgers[tool][identifier])
            tools[tool] = {"artifact": bound}
            if bound["status"] in {"empty", "returned"}:
                epub = root / tool / f"{identifier}.epub"
                tools[tool]["scores"] = assess(epub, references[identifier])
                require(digest(epub.read_bytes()) == bound["epub_sha256"],
                        f"EPUB changed during scoring for {tool}/{identifier}")
        documents.append({"id": identifier, "reference": proof[identifier], "tools": tools})
    common = [doc for doc in documents if all("scores" in doc["tools"][tool] for tool in TOOLS)]
    return {
        "version": 1, "official": False, "selection_sha256": SELECTION_PIN,
        "scope": {
            "stories": "Primary-language and English publisher paragraphs by linked edition page. "
                       "PDF text confirmation is counted separately from page-linked publisher evidence "
                       "for shaped Arabic and Bengali text. Order is required between pages.",
            "articles": "Body and section paragraphs with matching PDF text. Inline formula checks use "
                        "supported publisher MathML where surrounding prose has a unique PDF text witness.",
            "excluded": "Headings, reference lists, tables, formula display blocks, illustration fidelity, "
                        "language tagging, screen fit, and unsupported or unconfirmed article prose.",
        },
        "tools": metadata, "documents": documents,
        "refusals": {tool: [doc["id"] for doc in documents
                            if doc["tools"][tool]["artifact"]["status"] == "refused"] for tool in TOOLS},
        "all_scored": {tool: total(documents, tool) for tool in TOOLS},
        "common_scored": {"ids": [doc["id"] for doc in common],
                          "tools": {tool: total(common, tool) for tool in TOOLS}},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, default=Path("docs/prospective20-selection.json"))
    parser.add_argument("--root", type=Path, default=Path("work/prospective20"))
    parser.add_argument("--out", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--freeze", action="store_true")
    mode.add_argument("--reference-lock", type=Path)
    args = parser.parse_args()
    rows, references = load_references(args.selection, args.root)
    proof = report_references(rows, references)
    lock = {"version": 1, "selection_sha256": SELECTION_PIN, "documents": proof}
    if args.freeze:
        write_new(args.out, lock)
    else:
        data = args.reference_lock.read_bytes()
        require(read_json(data) == lock, "Source obligations differ from frozen reference lock")
        result = report(args.root, rows, references, proof)
        result["reference_lock_sha256"] = digest(data)
        write_new(args.out, result)


if __name__ == "__main__":
    main()
