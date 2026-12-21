"""Build an unreviewed body draft from a pinned PLOS JATS manuscript and PDF."""

import argparse
from collections import Counter
from copy import copy
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree as ET

from .catalog import load_catalog


DOI_PATTERN = r"10\.1371/journal\.pone\.[0-9]+"
PDF_DOI = re.compile(rf"\bPLOS ONE\b[^\n]*?doi\.org/({DOI_PATTERN})(?![\w.])", re.I)
OBLIGATION_TYPES = {
    "disp-formula": "display-math",
    "disp-formula-group": "display-math-group",
    "inline-formula": "inline-math",
    "fig": "figure",
    "fig-group": "figure-group",
    "table-wrap": "table",
    "table-wrap-group": "table-group",
    "graphic": "graphic",
    "inline-graphic": "graphic",
}
INLINE = {
    "bold", "italic", "monospace", "overline", "sc", "strike", "styled-content",
    "sub", "sup", "underline", "xref", "ext-link", "named-content", "email",
}
CONTAINERS = {"body", "sec", "list", "list-item", "disp-quote", "boxed-text"}
PROSE = {"p", "title", "label"}
XLINK = "{http://www.w3.org/1999/xlink}href"


def _publisher_doi(url: str, path: str, kind: str | None = None) -> str:
    parsed = urlsplit(url)
    params = parse_qs(parsed.query)
    dois = params.get("id", [])
    if (
        parsed.scheme != "https"
        or parsed.netloc != "journals.plos.org"
        or parsed.path != path
        or len(dois) != 1
        or not re.fullmatch(DOI_PATTERN, dois[0], re.I)
        or (kind is not None and params.get("type") != [kind])
    ):
        raise ValueError(f"expected PLOS ONE {kind or 'article'} URL with one article DOI")
    return dois[0].lower()


def _local_name(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _text(element: ET.Element | None) -> str:
    return " ".join("".join(element.itertext()).split()) if element is not None else ""


def _xml_article(source: bytes) -> tuple[ET.Element, str]:
    try:
        xml = source.decode("utf-8-sig")
        if re.search(r"<!ENTITY\b", xml):
            raise ValueError("JATS entity declarations are unsupported")
        root = ET.fromstring(xml)
    except (UnicodeDecodeError, ET.ParseError) as error:
        raise ValueError(f"invalid UTF-8 JATS XML: {error}") from error
    if _local_name(root) != "article":
        raise ValueError("JATS root must be article")
    doi_elements = [
        element for element in root.findall("./{*}front/{*}article-meta/{*}article-id")
        if element.get("pub-id-type") == "doi"
    ]
    if len(doi_elements) != 1 or not re.fullmatch(DOI_PATTERN, _text(doi_elements[0]), re.I):
        raise ValueError("expected exactly one PLOS ONE DOI in JATS article metadata")
    return root, _text(doi_elements[0]).lower()


def _extract_body(body: ET.Element) -> tuple[dict, list[dict]]:
    obligations = []

    def children_with_paths(element, path):
        positions = Counter()
        for child in element:
            tag = _local_name(child)
            positions[tag] += 1
            yield child, f"{path}/{tag}[{positions[tag]}]"

    def collect_nested(element, path, parent_obligation):
        for child, child_path in children_with_paths(element, path):
            tag = _local_name(child)
            if tag in OBLIGATION_TYPES and OBLIGATION_TYPES[tag] != "graphic":
                visit(child, child_path, parent_obligation=parent_obligation)
            else:
                collect_nested(child, child_path, parent_obligation)

    def visit(element, path, section_depth=0, *, parent_obligation=None):
        tag = _local_name(element)
        source = {"path": path, "id": element.get("id") or element.get("{http://www.w3.org/XML/1998/namespace}id")}
        node = {"tag": tag, "source": source}
        if tag in OBLIGATION_TYPES:
            # The tail belongs to the parent and may contain subsequent prose.
            detached = copy(element)
            detached.tail = None
            obligation = {
                "type": OBLIGATION_TYPES[tag],
                "source": source,
                "label": _text(element.find("./{*}label")),
                "caption": _text(element.find("./{*}caption")),
                "asset_references": list(dict.fromkeys(
                    child.get(XLINK) for child in element.iter()
                    if _local_name(child) in {"graphic", "inline-graphic", "media"}
                    and child.get(XLINK)
                )),
                "xml": ET.tostring(detached, encoding="unicode"),
                "review": "required",
                "parent_obligation": parent_obligation,
            }
            obligations.append(obligation)
            collect_nested(element, path, path)
            return {**node, "obligation": path}
        if tag == "sec":
            section_depth += 1
        if tag == "title":
            node["section_depth"] = section_depth
        node["content"] = []
        if element.attrib:
            node["attributes"] = dict(element.attrib)
        if tag not in CONTAINERS | PROSE | INLINE:
            node["review"] = "unsupported-element"
        if element.text and (element.text.strip() or tag in PROSE | INLINE):
            node["content"].append(element.text)
        for child, child_path in children_with_paths(element, path):
            node["content"].append(visit(child, child_path, section_depth))
            if child.tail and (child.tail.strip() or tag in PROSE | INLINE):
                node["content"].append(child.tail)
        return node

    return visit(body, "/article/body[1]"), obligations


def _prose_anchors(node: dict):
    if node.get("obligation") or node.get("review"):
        return
    if node["tag"] in PROSE:
        # Find uninterrupted prose around structured content.
        def parts(current):
            for item in current.get("content", []):
                if isinstance(item, str):
                    yield item
                elif item["tag"] in INLINE and "content" in item:
                    yield from parts(item)
                else:
                    yield "\0"

        yield node["source"]["path"], "".join(parts(node)).split("\0")
    for child in node["content"]:
        if isinstance(child, dict):
            yield from _prose_anchors(child)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("\u00ad", "")
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
    return " ".join(re.findall(r"[^\W_]+", text))


def _diagnose(body: dict, pages: list[str]) -> dict:
    pdf_text = " " + " ".join(map(_normalize, pages)) + " "
    counts = Counter()
    review = []
    cursor = 0
    for path, parts in _prose_anchors(body):
        words = max((_normalize(part).split() for part in parts), key=len)
        if len(words) < 8:
            counts["insufficient_prose"] += 1
            continue
        anchors = [" ".join(words[:12])]
        if len(words) > 24:
            anchors.append(" ".join(words[-12:]))
        for index, text in enumerate(anchors):
            needle = f" {text} "
            position = pdf_text.find(needle, max(0, cursor - 1))
            if position >= 0:
                cursor = position + len(needle)
                status = "found_in_order"
            elif needle in pdf_text:
                status = "found_before_previous_anchor"
            else:
                status = "not_found"
            counts[status] += 1
            if status != "found_in_order":
                review.append({"path": path, "anchor_index": index + 1, "status": status})
    return {
        "method": "sampled normalized prose anchors against sequential PDF text layer",
        "counts": dict(counts),
        "review": review,
    }


def build_draft(row: dict, pdf_path: Path, xml_path: Path, source_url: str, source_sha256: str) -> dict:
    """Validate identifiers and byte pins, then return a local unreviewed draft."""
    doi = _publisher_doi(row["url"], "/plosone/article/file", "printable")
    if _publisher_doi(row["provenance"], "/plosone/article") != doi:
        raise ValueError("catalog PDF and provenance DOIs differ")
    if _publisher_doi(source_url, "/plosone/article/file", "manuscript") != doi:
        raise ValueError("source URL DOI differs from catalog DOI")
    pdf = pdf_path.read_bytes()
    if sha256(pdf).hexdigest() != row["sha256"]:
        raise ValueError("PDF SHA-256 mismatch")
    if not pdf.startswith(b"%PDF-"):
        raise ValueError("invalid PDF header")
    xml = xml_path.read_bytes()
    if not re.fullmatch(r"[a-f0-9]{64}", source_sha256) or sha256(xml).hexdigest() != source_sha256:
        raise ValueError("JATS SHA-256 mismatch")
    root, xml_doi = _xml_article(xml)
    if xml_doi != doi:
        raise ValueError("JATS article DOI differs from catalog DOI")
    source_bodies = root.findall("./{*}body")
    if len(source_bodies) != 1 or len(source_bodies[0]) == 0:
        raise ValueError("expected one nonempty JATS article body")
    try:
        import pymupdf
    except ImportError as error:
        raise ValueError("install reflowbench[review] to read the PDF") from error
    try:
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            pages = [page.get_text() for page in document]
    except (RuntimeError, ValueError) as error:
        raise ValueError(f"could not read PDF: {error}") from error
    pdf_dois = {match.lower() for match in PDF_DOI.findall(pages[0])} if pages else set()
    if pdf_dois != {doi}:
        raise ValueError("first-page PLOS ONE PDF DOI is missing, ambiguous, or differs from catalog DOI")
    body, obligations = _extract_body(source_bodies[0])
    excluded = Counter(
        _local_name(child) for child in root
        if _local_name(child) not in {"body", "processing-meta"}
    )
    return {
        "format_version": 1,
        "status": "unreviewed",
        "provenance": {
            "candidate_id": row["id"],
            "catalog_doi": doi,
            "pdf": {"url": row["url"], "sha256": row["sha256"], "first_page_doi": doi},
            "jats": {"url": source_url, "sha256": source_sha256, "article_doi": xml_doi},
            "publisher_article": row["provenance"],
            "catalog_licence": row["licence"],
        },
        "body": body,
        "obligations": obligations,
        "excluded_article_parts": dict(excluded),
        "diagnostics": _diagnose(body, pages),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("candidate_id")
    parser.add_argument("--pdf", required=True, type=Path)
    parser.add_argument("--xml", required=True, type=Path)
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--source-sha256", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        row = next((row for row in load_catalog([args.catalog]) if row["id"] == args.candidate_id), None)
        if row is None:
            raise ValueError(f"unknown candidate ID: {args.candidate_id}")
        draft = build_draft(row, args.pdf, args.xml, args.source_url, args.source_sha256)
        with args.out.open("x", encoding="utf-8") as handle:
            json.dump(draft, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
