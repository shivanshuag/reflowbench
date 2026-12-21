#!/usr/bin/env python3
"""Record bounded equation excerpts from ALCO publisher TeX without executing it."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

HOST = "alco.centre-mersenne.org"
LIMIT = 512 * 1024
TITLE = re.compile(rb"(?m)^\s*\\title\s*(?:\[[^\]]*\]\s*)?\{")
DISPLAY = re.compile(
    rb"\\\[(?P<bracket>.*?)\\\]|"
    rb"\\begin\{(?P<env>equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?)\}"
    rb"(?P<environment>.*?)\\end\{(?P=env)\}", re.S,
)


def title_text(data):
    match = TITLE.search(data)
    if not match:
        return ""
    depth = 1
    for end in range(match.end(), len(data)):
        if data[end] == ord("{"):
            depth += 1
        elif data[end] == ord("}"):
            depth -= 1
            if depth == 0:
                return data[match.end():end].decode("utf-8")
    return ""


def normalized_title(title):
    title = re.sub(r"\\texorpdfstring\{((?:[^{}]|\{[^{}]*\})*)\}\{[^{}]*\}", r"\1", title)
    title = re.sub(r"\\+(?:mathrm|text|emph|mathbf)\b", "", title)
    return "".join(char for char in title.casefold() if char.isalnum())


def evidence(row, source, data, pdf=None):
    number = re.fullmatch(r"alco-(\d+)", row["id"])
    if not number:
        raise ValueError("Expected an ALCO catalog ID")
    doi = f"10.5802/alco.{number[1]}"
    if row["url"] != f"https://{HOST}/item/{doi}.pdf":
        raise ValueError("Catalog PDF route does not match the ALCO DOI")
    expected = row["sha256"]
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise ValueError("Invalid catalog PDF digest")
    if pdf is not None and sha256(pdf).hexdigest() != expected:
        raise ValueError("Local PDF digest differs from the catalog")
    url = urlsplit(source.get("url") or "")
    if (source["id"], source["pdf_sha256"], source["status"], source["kind"]) != (
        row["id"], expected, "retrieved", "tex"
    ):
        raise ValueError("Source record does not match retrieved catalog TeX")
    route = rf"/article/{re.escape(doi)}/file/src/tex/ALCO_[A-Za-z0-9_]+\.tex"
    if (url.scheme, url.netloc, url.query, url.fragment) != ("https", HOST, "", "") or not re.fullmatch(
        route, url.path
    ):
        raise ValueError("Expected the ALCO publisher TeX route for the catalog DOI")
    if not data or len(data) > LIMIT or b"\0" in data:
        raise ValueError("TeX file falls outside the supported text size")
    data.decode("utf-8")
    if not re.search(rb"(?m)^\s*\\documentclass\s*(?:\[[^\]]*\])?\s*\{cedram\}", data):
        raise ValueError("Expected the publisher cedram document class")
    begin = re.search(rb"(?m)^\s*\\begin\{document\}", data)
    end = re.search(rb"(?m)^\s*\\end\{document\}", data)
    if not begin or not end or begin.end() >= end.start():
        raise ValueError("Expected a complete TeX document body")
    # Keep offsets valid after excluding comments, including commented displays.
    body = re.sub(rb"(?<!\\)%[^\r\n]*", lambda hit: b" " * len(hit[0]), data)
    title = title_text(body)
    if not title:
        raise ValueError("Expected a readable TeX title")
    equations = []
    for match in DISPLAY.finditer(body, begin.end(), end.start()):
        start, stop = match.span()
        equations.append({
            "byte_start": start,
            "byte_end": stop,
            "line_start": data.count(b"\n", 0, start) + 1,
            "line_end": data.count(b"\n", 0, stop) + 1,
            "tex": data[start:stop].decode("utf-8"),
        })
    return {
        "id": row["id"], "doi": doi, "pdf_sha256": expected,
        "local_pdf_verified": pdf is not None, "tex_sha256": sha256(data).hexdigest(),
        "source_url": source["url"], "tex_title": title,
        "normalized_title_agrees": normalized_title(title) == normalized_title(row["title"]),
        "equations": equations,
        "scope": "Literal display source candidates. Macros, rendering, layout, and PDF correspondence require review.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--tex-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--pdf-dir", type=Path)
    args = parser.parse_args()
    catalog = args.root / "corpus/catalog/papers.jsonl"
    sources = args.root / "corpus/sources/papers.jsonl"
    records = {row["id"]: row for row in map(json.loads, sources.read_text().splitlines())}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for row in map(json.loads, catalog.read_text().splitlines()):
        path = args.tex_dir / f'{row["id"]}.tex'
        if not row["id"].startswith("alco-") or not path.is_file():
            continue
        candidate = args.pdf_dir / f'{row["id"]}.pdf' if args.pdf_dir else None
        pdf = candidate.read_bytes() if candidate and candidate.is_file() else None
        with path.open("rb") as stream:
            result = evidence(row, records[row["id"]], stream.read(LIMIT + 1), pdf)
        output = args.output_dir / f'{row["id"]}.json'
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
