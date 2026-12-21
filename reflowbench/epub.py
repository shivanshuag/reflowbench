"""Read the EPUB 3 logical spine, and compare optional structure answer keys.

This measures DOM text, not a rendered page. CSS, SVG drawing order, generated
content, image alternatives and PDF furniture are not inferred here. Character
metrics consume the text separately from these optional structural probes.
"""

import posixpath
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

_EPUB_TYPE = "{http://www.idpf.org/2007/ops}type"
_BLOCK = set("""
    address article aside blockquote br caption dd div dl dt figcaption
    figure footer h1 h2 h3 h4 h5 h6 header hr li main ol p pre section
    table tbody td tfoot th thead tr ul
""".split())
_SKIP = {"script", "style", "template", "nav", "annotation", "annotation-xml", "svg"}
_LISTS = ("headings", "nav", "captions", "superscripts", "subscripts", "expressions")


def _tag(node):
    return node.tag.rsplit("}", 1)[-1]


def _label(text):
    # Preserve case, punctuation, direction, scripts and math glyph distinctions.
    return unicodedata.normalize("NFC", " ".join(text.split()))


def _target(path, href):
    url = urlsplit(href)
    if url.scheme or url.netloc:
        return None
    if url.path:
        path = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(url.path)))
    return path, unquote(url.fragment)


def _hidden(node):
    return "hidden" in node.attrib or _tag(node) in _SKIP


def _text(node, *, skip_tables=False):
    """Keep inline text contiguous, including tails of ignored children."""
    if _hidden(node) or (skip_tables and _tag(node) == "table"):
        return
    block = _tag(node) in _BLOCK
    if block:
        yield "\n"
    if node.text:
        yield node.text
    for child in node:
        yield from _text(child, skip_tables=skip_tables)
        if child.tail:
            yield child.tail
    if block:
        yield "\n"


def _visible(node):
    if _hidden(node):
        return
    yield node
    for child in node:
        yield from _visible(child)


def _value(node):
    return _label("".join(_text(node)))


def _row_cells(table):
    for element in table:
        if _hidden(element):
            continue
        if _tag(element) in {"thead", "tbody", "tfoot"}:
            yield from _row_cells(element)
        elif _tag(element) == "tr":
            yield [c for c in element if _tag(c) in {"td", "th"} and not _hidden(c)]


def _cell_tables(node):
    for child in node:
        if _hidden(child):
            continue
        if _tag(child) == "table":
            yield child
        else:
            yield from _cell_tables(child)


def _nested_tables(cells):
    parent = [[_label("".join(_text(cell, skip_tables=True))) for cell in row] for row in cells]
    for row_index, row in enumerate(cells):
        for column_index, cell in enumerate(row):
            for table in _cell_tables(cell):
                yield {
                    "parent": parent,
                    "row": row_index,
                    "column": column_index,
                    "rows": [[_value(cell) for cell in row] for row in _row_cells(table)],
                }


def read_epub(path: Path) -> dict:
    """Read chapters in OPF order. Count navigation separately from body text."""
    book = {key: [] for key in (*_LISTS, "tables", "nested_tables", "math_superscripts")}
    counts = Counter(dict.fromkeys("""
        headings nav nav_matched broken_nav tables rows cells figures images
        images_with_alt links broken_links external_links superscripts subscripts
        notes noterefs lists math captions paragraphs list_items code_blocks
        pagebreaks rtl_blocks nav_heading_targets headings_in_nav
    """.split(), 0))
    text, links, nav = [], [], []
    ids, heads = set(), {}

    with ZipFile(path) as archive:
        members = set(archive.namelist())
        package = ET.fromstring(archive.read("META-INF/container.xml")).find(".//{*}rootfile")
        opf = package.attrib["full-path"]
        root = ET.fromstring(archive.read(opf))
        items = {n.attrib["id"]: n for n in root.findall("./{*}manifest/{*}item")}
        spine = [items[i.attrib["idref"]] for i in root.findall("./{*}spine/{*}itemref")]
        navigation = [i for i in items.values() if "nav" in i.get("properties", "").split()]
        for item in navigation + [i for i in spine if i not in navigation]:
            chapter = _target(opf, item.attrib["href"])[0]
            html = ET.fromstring(archive.read(chapter))
            ids.update((chapter, n.get("id")) for n in html.iter() if n.get("id"))
            if item in navigation:
                for toc in html.iterfind(".//{*}nav"):
                    if "toc" in toc.get(_EPUB_TYPE, "").split() or toc.get("role") == "doc-toc":
                        for a in toc.iterfind(".//{*}a[@href]"):
                            book["nav"].append(_value(a))
                            nav.append(_target(chapter, a.get("href")))
                continue

            body = html.find("{*}body")
            if body is None:
                raise ValueError(f"No XHTML body in {chapter}")
            text.append("".join(_text(body)))
            for n in _visible(body):
                tag = _tag(n)
                types = n.get(_EPUB_TYPE, "").split()
                if re.fullmatch("h[1-6]", tag):
                    label = _value(n)
                    book["headings"].append(label)
                    if n.get("id"):
                        heads[chapter, n.get("id")] = label
                elif tag == "table":
                    cells = list(_row_cells(n))
                    rows = [[_value(cell) for cell in row] for row in cells]
                    book["nested_tables"].extend(_nested_tables(cells))
                    book["tables"].append(rows)
                    counts["rows"] += len(rows)
                    counts["cells"] += sum(map(len, rows))
                elif n.tag == "{http://www.w3.org/1998/Math/MathML}msup" and len(n) == 2:
                    book["math_superscripts"].append({"base": _value(n[0]), "exponent": _value(n[1])})
                elif tag == "img":
                    counts["images"] += 1
                    counts["images_with_alt"] += bool(n.get("alt", "").strip())
                elif tag == "a" and "href" in n.attrib:
                    links.append(_target(chapter, n.get("href")))
                elif tag in {"sup", "sub", "figcaption", "caption", "math"}:
                    key = {"sup": "superscripts", "sub": "subscripts",
                           "math": "expressions"}.get(tag, "captions")
                    book[key].append(_value(n))
                elif tag in {"figure", "ul", "ol", "dl", "p", "li", "pre"}:
                    key = {"figure": "figures", "p": "paragraphs", "li": "list_items",
                           "pre": "code_blocks"}.get(tag, "lists")
                    counts[key] += 1
                if types:
                    counts["notes"] += "footnote" in types or "endnote" in types
                    counts["noterefs"] += "noteref" in types
                    counts["pagebreaks"] += "pagebreak" in types
                if tag in _BLOCK and n.get("dir") == "rtl":
                    counts["rtl_blocks"] += 1

    def broken(target):
        name, fragment = target
        return name not in members or bool(fragment and target not in ids)

    counts.update({k: len(book[k]) for k in (*_LISTS, "tables", "nested_tables", "math_superscripts") if k != "expressions"})
    counts["math"] = len(book["expressions"])
    counts["links"] = len(links)
    counts["external_links"] = links.count(None)
    counts["broken_links"] = sum(broken(t) for t in links if t is not None)
    counts["broken_nav"] = sum(t is None or broken(t) for t in nav)
    counts["nav_heading_targets"] = sum(t in heads for t in nav)
    counts["nav_matched"] = sum(heads.get(t) == s for t, s in zip(nav, book["nav"]))
    counts["headings_in_nav"] = len(set(heads).intersection(nav))
    book["text"] = "\n".join(text).strip()
    book["counts"] = dict(counts)
    return book


def _ordered(expected, actual):
    """Length of a longest common subsequence using a bit per expected item."""
    masks = {}
    for i, token in enumerate(expected):
        masks[token] = masks.get(token, 0) | (1 << i)
    state = 0
    for token in actual:
        matched = state | masks.get(token, 0)
        state = matched & ~(matched - ((state << 1) | 1))
    return state.bit_count()


def score_structure(book: dict, truth: dict) -> dict[str, int]:
    """Score only supplied keys. Matching consumes duplicates once.

    Expressions and passages are literal probes in selectable body text, including unmarked
    formulae. Their actual count covers only the supplied search strings. For
    tables the nested shape must match, rows and cells also score independently.
    """
    scores = {}

    def compare(key, expected, actual):
        scores[key + "_expected"] = len(expected)
        scores[key + "_actual"] = len(actual)
        scores[key + "_matched"] = (Counter(expected) & Counter(actual)).total()
        scores[key + "_ordered"] = _ordered(expected, actual)

    for key in (*_LISTS, "passages"):
        if key not in truth:
            continue
        expected = [_label(x) for x in truth[key]]
        if key in {"expressions", "passages"}:
            body = _label(book.get("text", ""))
            if "" in expected:
                raise ValueError("A text probe must contain visible text")
            hits = [(m.start(), s) for s in set(expected) for m in re.finditer(re.escape(s), body)]
            actual = [s for _, s in sorted(hits)]
        else:
            actual = [_label(x) for x in book.get(key, [])]
        compare(key, expected, actual)

    if "tables" in truth:
        def tables(d):
            return [tuple(tuple(_label(x) for x in row) for row in table)
                    for table in d.get("tables", [])]

        left, right = tables(truth), tables(book)
        for key in ("tables", "rows", "cells"):
            compare(key, left, right)
            if key != "cells":
                left = [x for group in left for x in group]
                right = [x for group in right for x in group]
    if "math_superscripts" in truth:
        def attachments(records):
            return [(_label(record["base"]), _label(record["exponent"])) for record in records]

        compare("math_superscripts", attachments(truth["math_superscripts"]),
                attachments(book.get("math_superscripts", [])))

    if "nested_tables" in truth:
        def matrix(rows):
            return tuple(tuple(_label(cell) for cell in row) for row in rows)

        def nested(records):
            return [
                (matrix(record["parent"]), record["row"], record["column"], matrix(record["rows"]))
                for record in records
            ]

        compare("nested_tables", nested(truth["nested_tables"]), nested(book.get("nested_tables", [])))
    return scores
