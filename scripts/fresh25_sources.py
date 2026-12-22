"""Rebuild fresh25 obligations from hash-pinned upstream PDFs and their companion sources."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from html.parser import HTMLParser
import re
from urllib.request import urlopen
from xml.etree import ElementTree as ET

import pymupdf

from reflowbench.epub import _label
from scripts import jats_structure
from scripts.prospective20 import LINE_HYPHEN, article_reference, canonical, story_reference
from scripts.reviewed_comparison import digest, read_json, require


SOURCE_SUFFIX = {"story": "html", "html": "html", "jats": "xml", "linked-transcript": "pdf"}
IDENTIFIER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class BookBlocks(HTMLParser):
    """Collect publisher HTML paragraphs and inventory markup used in the edition."""

    def __init__(self):
        super().__init__()
        self.paragraphs = []
        self.current = None
        self.skip = None
        self.non_prose_depth = 0
        self.counts = Counter()

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template"}:
            self.skip = tag
        if self.skip:
            return
        if tag in {"p", "table", "tr", "td", "th", "figure"}:
            self.counts[tag] += 1
        if tag in {"table", "figure", "nav"}:
            self.non_prose_depth += 1
        if tag == "p" and not self.non_prose_depth:
            self.current = []
        if tag == "br" and self.current is not None:
            self.current.append(" ")

    def handle_endtag(self, tag):
        if tag == self.skip:
            self.skip = None
        elif tag in {"table", "figure", "nav"} and not self.skip:
            self.non_prose_depth -= 1
        elif tag == "p" and self.current is not None and not self.skip:
            self.paragraphs.append(_label("".join(self.current)))
            self.current = None

    def handle_data(self, data):
        if self.current is not None and not self.skip:
            self.current.append(data)


def book_reference(data, pdf_pages):
    parser = BookBlocks()
    parser.feed(data.decode("utf-8-sig"))
    parser.close()

    pdf_text = "\n".join(pdf_pages)
    witnesses = dict.fromkeys((canonical(pdf_text), canonical(LINE_HYPHEN.sub("", pdf_text))))
    # Confirm whole paragraphs once in the source and once in the PDF. Check
    # source order against PDF paragraph starts and exclude edition mismatches.
    normalized = [canonical(paragraph) for paragraph in parser.paragraphs]
    frequency = Counter(normalized)
    prose = []
    for witness in witnesses:
        matches = []
        prev = 0
        for index, (paragraph, key) in enumerate(zip(parser.paragraphs, normalized, strict=True), 1):
            if len(key) < 24 or frequency[key] != 1:
                continue
            start = witness.find(key, prev)
            if start < 0 or witness.count(key) != 1:
                continue
            matches.append({"id": f"paragraph-{index}", "kind": "paragraph", "text": paragraph})
            prev = start + len(key)
        if len(matches) > len(prose):
            prose = matches
    return prose, [], {
        "html_paragraph_candidates": len(parser.paragraphs),
        "pdf_confirmed_paragraphs": len(prose),
        "source_tables": parser.counts["table"],
        "source_table_rows": parser.counts["tr"],
        "source_table_cells": parser.counts["th"] + parser.counts["td"],
        "source_figures": parser.counts["figure"],
    }


def transcript_reference(data, pdf_pages, selection):
    """Use the Archives' separately typeset transcript of this facsimile page."""
    with pymupdf.open(stream=data, filetype="pdf") as transcript:
        require(len(transcript) == len(pdf_pages) == 1, "Unexpected Constitution page inventory")
        text = _label(transcript[0].get_text())
    preamble, article = text.split(selection["article_heading"], 1)
    sections = re.split(r"(?=Section\. \d+\.)", article.strip())
    require(len(sections) == selection["last_complete_section"] + 2 and not sections[0] and
            all(section.startswith(f"Section. {index}.") for index, section in enumerate(sections[1:], 1)),
            "Unexpected linked transcription section inventory")
    # The printed transcript ends partway through Section 6 at the page turn.
    passages = [preamble.strip(), *(section.strip() for section in sections[1:-1])]
    ids = ("preamble", *(f"section-{index}" for index in range(1, len(passages))))
    nodes = [{"id": identifier, "kind": "paragraph", "text": passage}
             for identifier, passage in zip(ids, passages, strict=True)]
    return nodes, [], {
        "publisher_linked_transcript_passages": len(nodes),
        "pdf_confirmed_passages": sum(canonical(node["text"]) in canonical(pdf_pages[0])
                                      for node in nodes),
        "partial_transcript_sections_excluded": 1,
    }


def reference(row, pdf, source):
    kind = row["source_kind"]
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        pages = [page.get_text() for page in document]
        metadata = document.metadata
    if kind == "story":
        prose, math, evidence = story_reference(
            source, pages, row["source_url"], row["pdf_url"], row["languages"][0]
        )
    elif kind == "jats":
        prose, math, evidence = article_reference(source, pages)
        structure = jats_structure.counts(jats_structure.structure(source))
        for key in ("table_wrappers", "tables", "table_rows", "table_cells", "figures"):
            evidence[f"source_{key}"] = structure[key]
        body = ET.fromstring(source).find("body")
        evidence["source_display_formulas"] = sum(1 for _ in body.iter("disp-formula"))
        evidence["source_inline_formulas"] = sum(1 for _ in body.iter("inline-formula"))
    elif kind == "linked-transcript":
        prose, math, evidence = transcript_reference(source, pages, row["transcript"])
    else:
        prose, math, evidence = book_reference(source, pages)
    require(prose, f"No prose obligations for {row['id']}")
    return {"prose": prose, "math": math, "evidence": {
        **evidence,
        "languages": row["languages"],
        "pdf_pages": len(pages),
        "pdf_pages_without_extracted_text": sum(not page.strip() for page in pages),
        "pdf_extracted_replacement_characters": sum(page.count("\ufffd") for page in pages),
        "pdf_creator": metadata.get("creator") or "",
        "pdf_producer": metadata.get("producer") or "",
    }}


def selection_rows(selection_path):
    selection = read_json(selection_path.read_bytes())
    rows = selection["documents"]
    require(selection["version"] == 1 and len(rows) == 25, "Invalid fresh25 manifest")
    require(len({row["id"] for row in rows}) == len({row["pdf_sha256"] for row in rows}) == 25,
            "Fresh25 contains duplicate document IDs or PDF digests")
    require(len({row["publisher"] for row in rows}) >= 10, "Fresh25 publisher coverage differs")
    for row in rows:
        identifier = row["id"]
        require(IDENTIFIER.fullmatch(identifier), f"Invalid fresh25 ID {identifier!r}")
        suffix = SOURCE_SUFFIX.get(row["source_kind"])
        require(suffix and suffix == row["source_suffix"], f"Invalid source type for {identifier}")
    return rows


def load_references(selection_path, root):
    rows = selection_rows(selection_path)
    references = {}
    for row in rows:
        identifier = row["id"]
        suffix = row["source_suffix"]
        pdf = (root / "pdfs" / f"{identifier}.pdf").read_bytes()
        source = (root / "sources" / f"{identifier}.{suffix}").read_bytes()
        require(digest(pdf) == row["pdf_sha256"] and digest(source) == row["source_sha256"],
                f"Pinned source differs for {identifier}")
        references[identifier] = reference(row, pdf, source)
    return rows, references


def fetch_pinned(url, sha256, path):
    if path.exists():
        require(digest(path.read_bytes()) == sha256, f"Pinned file differs for {path.name}")
        return
    require(url.startswith("https://"), f"Expected an HTTPS upstream URL for {path.name}")
    with urlopen(url, timeout=90) as response:
        data = response.read()
    require(digest(data) == sha256, f"Upstream digest differs for {path.name}")
    with path.open("xb") as output:
        output.write(data)


def fetch_row(row, root):
    identifier = row["id"]
    fetch_pinned(row["pdf_url"], row["pdf_sha256"], root / "pdfs" / f"{identifier}.pdf")
    source_suffix = row["source_suffix"]
    fetch_pinned(row["source_url"], row["source_sha256"],
                 root / "sources" / f"{identifier}.{source_suffix}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, default=Path("docs/fresh25-selection.json"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true", help="Fetch missing inputs and verify their digests")
    args = parser.parse_args()
    if args.fetch:
        rows = selection_rows(args.selection)
        for directory in ("pdfs", "sources"):
            (args.root / directory).mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=6) as executor:
            for future in [executor.submit(fetch_row, row, args.root) for row in rows]:
                future.result()
    rows, _ = load_references(args.selection, args.root)
    print(f"Verified source-backed inputs for {len(rows)} documents.")


if __name__ == "__main__":
    main()
