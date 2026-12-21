#!/usr/bin/env python3
"""Probe publisher source representations without storing article bodies."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen

CATALOGS = ("papers", "nontex", "global")
LIMIT = 384 * 1024
TIMEOUT = 8
PREFERENCE = ("jats", "xml", "tex", "html", "odt", "docx", "epub", "other")
SOURCE_LABEL = re.compile(r"^(?:full[- ]?text\s+)?(?:jats|xml|html|latex|la\s*tex|tex|epub|docx|odt)(?:\s+file)?$", re.I)


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.current = None
        self.label = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.current = dict(attrs).get("href")
            self.label = []

    def handle_data(self, data):
        if self.current:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.current:
            self.links.append((self.current, " ".join("".join(self.label).split())))
            self.current = None


def fetch(url):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; ReflowBench source audit)",
                                    "Range": f"bytes=0-{LIMIT - 1}"})
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            if urlsplit(response.url).scheme == "https":
                data = response.read(LIMIT)
                encoding = response.headers.get_content_charset() or "utf-8"
                return response.url, data.decode(encoding, errors="replace")
    except (HTTPError, URLError, OSError, ValueError, LookupError):
        pass
    return url, None


def variant(url, *, path=None, query=None):
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, path or parts.path, query or "", ""))


def candidates(row):
    pdf = row["url"].split("#")[0]
    landing = row["provenance"].split("#")[0]
    host = urlsplit(pdf).hostname or ""
    path = urlsplit(pdf).path
    if host == "journals.plos.org":
        yield pdf.replace("type=printable", "type=manuscript")
    elif row["id"] == "alco-403":
        yield urljoin(pdf, "/article/10.5802/alco.403/file/src/tex/ALCO_2025__8_1_157_0.tex")
    elif host == "ejde.math.txstate.edu":
        yield pdf.removesuffix(".pdf") + ".tex"
        yield urljoin(pdf, "abstr.html")
        if row["id"] == "ejde-2024-75":
            yield pdf.replace(host, "ejde.math.unt.edu").removesuffix(".pdf") + ".tex"
    elif "elifesciences.org" in host:
        stem = path.split("/")[-1].removesuffix(".pdf")
        yield f"https://raw.githubusercontent.com/elifesciences/elife-article-xml/master/articles/{stem}.xml"
    elif host == "f1000research.com":
        yield landing.rstrip("/") + "/xml"
    elif "scielo.br" in host:
        lang = parse_qs(urlsplit(pdf).query).get("lang", ["pt"])[0]
        yield variant(pdf, query=urlencode({"format": "xml", "lang": lang}))
        yield variant(pdf, query=urlencode({"format": "html", "lang": lang}))
    elif host == "www.jstage.jst.go.jp":
        yield pdf.replace("/_pdf", "/_html")
        yield pdf.replace("/_pdf", "/_article")
    elif host == "reference-global.com":
        yield "https://doi.org/" + path.split("/download/article/")[1].removesuffix(".pdf")
    elif host == "epub.uni-regensburg.de":
        yield variant(pdf, path="/" + path.split("/")[1] + "/")
    elif host == "www.cambridge.org":
        match = re.search(r"/content/view/([A-F0-9]+)/", path)
        if match:
            yield "https://www.cambridge.org/core/article/" + match[1]
            yield variant(pdf, path=path[:path.index(".pdf")] + ".xml")
    elif re.search(r"/article/(download|view)/\d+/\d+", path):
        article_path = re.sub(r"/article/(?:download|view)/(\d+)/.*", r"/article/view/\1", path)
        yield variant(pdf, path=article_path)
    elif "/catalog/download/" in path:
        book_path = re.sub(r"/catalog/download/(\d+)/.*", r"/catalog/book/\1", path)
        yield variant(pdf, path=book_path)
    elif re.search(r"/article_\d+_", path):
        yield variant(pdf, path=re.sub(r"(/article_\d+)_.*\.pdf", r"\1.html", path))
    elif host == "dergipark.org.tr":
        if "/article/" in landing or "/issue/" in landing:
            yield landing
        else:
            yield "https://dergipark.org.tr/en/search?" + urlencode({"q": row["title"], "section": "articles"})
    if landing != pdf:
        yield landing
    elif path.endswith(".pdf") and host not in {"www.cambridge.org", "reference-global.com"}:
        yield variant(pdf, path=path.removesuffix(".pdf") + ".html")
    elif not query_is_pdf(pdf) and landing == pdf:
        yield landing
    else:
        yield pdf


def query_is_pdf(url):
    path = urlsplit(url).path
    return re.search(r"(?:\.pdf|/_pdf|/download/|/article/view/\d+/\d+)", path) or "format=pdf" in url


def body_kind(data):
    if re.search(r"<article[\s>]", data, re.I) and re.search(r"<body(?:\s[^>]*)?>", data, re.I):
        if re.search(r"<article-meta[\s>]", data, re.I) and re.search(r"<body\b[\s\S]*?<sec\b", data, re.I):
            return "jats"
    if re.search(r"\\begin\{document\}|\\(?:documentclass|documentstyle)\b", data):
        if len(data) >= 1200 and re.search(r"\\(?:section\*?|begin\{(?:abstract|theorem|proof)\})", data):
            return "tex"
    if data.lstrip().startswith("<?xml") and re.search(r"<(?:body|full-text)\b[^>]*>[\s\S]{1500,}", data, re.I):
        if re.search(r"<(?:p|para|section)\b", data, re.I):
            return "xml"
    html_body = re.search(
        r'<(?:div|section|article)\b[^>]*(?:id|class)=["\'][^"\']*'
        r'(?:article-body|articleBody|art-body|article__body|article__fulltext|article-fulltext|article-full-text|articleBodyContainer|main-content-area)[^"\']*["\']',
        data, re.I,
    )
    if html_body:
        body = data[html_body.end():]
        if len(re.findall(r"<p(?:\s[^>]*)?>\s*[^<]{90}", body, re.I)) >= 4:
            return "html"
    return None


def stable_https(url):
    parts = urlsplit(url)
    keys = {key.lower() for key in parse_qs(parts.query, keep_blank_values=True)}
    transient = {"signature", "expires", "awsaccesskeyid"}
    return (parts.scheme == "https" and not parts.username and not parts.password
            and not keys & transient and not any(key.startswith("x-amz-") for key in keys)
            and "cookies_not_supported" not in parts.query)


def explicit_links(data, url, pdf):
    parser = Links()
    parser.feed(data)
    pdf_path = urlsplit(pdf).path
    if "/issue/" in urlsplit(url).path:
        # Follow an issue entry only when its own article tile names the PDF.
        for tile in re.split(r'<(?:div|article)\b[^>]*class="[^"]*(?:card article-card|article-card)[^"]*"', data):
            if pdf_path not in tile:
                continue
            match = re.search(r'href="([^"]*/article/\d+)"', tile)
            if match:
                yield urljoin(url, match[1]), None
        return
    for href, label in parser.links:
        target = urljoin(url, href)
        parts = urlsplit(target)
        if not stable_https(target) or parts.fragment or query_is_pdf(target):
            continue
        suffix = Path(parts.path).suffix.lower().removeprefix(".")
        if "sitemap" in parts.path or "/esm/" in parts.path:
            continue
        if suffix in {"xml", "tex", "docx", "odt", "epub"}:
            yield target, suffix
        elif SOURCE_LABEL.fullmatch(label):
            yield target, suffix if suffix in PREFERENCE else label.lower().split()[0]
        elif re.fullmatch(r"(?:article )?(?:source files?|latex sources?)", label, re.I):
            yield target, "other"


def audit(row):
    pending = list(dict.fromkeys(candidates(row)))
    checked = []
    links = {}
    available = False
    verified = {}
    while pending and len(checked) < 8:
        url = pending.pop(0)
        if url in checked or not stable_https(url):
            continue
        checked.append(url)
        target, data = fetch(url)
        if data is None:
            continue
        if data.startswith("%PDF-"):
            continue
        available = True
        kind = body_kind(data) if urlsplit(url).hostname != "dergipark.org.tr" else None
        if kind:
            verified.setdefault(kind, url)
            if kind in {"jats", "tex"}:
                break
        for source, hint in explicit_links(data, target, row["url"]):
            if hint in PREFERENCE:
                links[source] = hint
            if source not in checked and source not in pending:
                pending.append(source)
        if len(pending) > 8:
            del pending[8:]
    result = dict(id=row["id"], pdf_sha256=row["sha256"], status="unavailable",
                  kind="none", url=None, evidence="Source probes yielded no accessible article page.",
                  checked=checked)
    if verified:
        kind = min(verified, key=PREFERENCE.index)
        result.update(status="retrieved", kind=kind, url=verified[kind],
                      evidence={"jats": "Retrieved JATS with article metadata and a sectioned body.",
                                "xml": "Retrieved XML with substantial structured article text.",
                                "tex": "Retrieved TeX with a document declaration and article structure.",
                                "html": "Retrieved publisher HTML containing substantial article paragraphs."}[kind])
    elif links:
        url = min(links, key=lambda link: PREFERENCE.index(links[link]))
        result.update(status="linked", kind=links[url], url=url,
                      evidence="Publisher links a source representation whose body could not be verified.")
    elif available:
        result.update(status="unresolved", evidence="Accessible pages yielded no verified body or explicit source file.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--workers", type=int, default=12, choices=range(1, 17), metavar="1–16")
    args = parser.parse_args()
    destination = args.root / "corpus/sources"
    destination.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        jobs = {}
        for name in CATALOGS:
            path = args.root / f"corpus/catalog/{name}.jsonl"
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            jobs[name] = pool.map(audit, rows)
        for name, results in jobs.items():
            output = destination / f"{name}.jsonl"
            temporary = output.with_suffix(".jsonl.tmp")
            with temporary.open("w", encoding="utf-8") as stream:
                for result in results:
                    stream.write(json.dumps(result, ensure_ascii=False) + "\n")
            temporary.replace(output)


if __name__ == "__main__":
    main()
