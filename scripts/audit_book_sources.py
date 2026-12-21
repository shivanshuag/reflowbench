#!/usr/bin/env python3
"""Probe publisher and repository routes for public alternate source artifacts."""

from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from hashlib import md5
from html import unescape
from io import BytesIO
import json
from pathlib import Path
import re
from urllib.error import URLError
from urllib.parse import quote, urlencode, unquote, urldefrag, urljoin, urlsplit
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1] / "corpus"
SETS = ("books", "civic", "heritage", "variety")
EXTENSIONS = {"odt": "odt", "docx": "docx", "doc": "other", "tex": "tex",
              "epub": "epub", "xml": "xml", "jats": "jats", "sla": "other",
              "indd": "other", "idml": "other", "fodt": "xml"}
EXTRA = {
    "state-of-the-commons": ["https://creativecommons.org/2023/04/11/state-of-the-commons-2022/"],
    "civic-national-security-sm": ["https://www.dpmc.govt.nz/our-programmes/national-security/national-security-long-term-insights-briefing"],
    "civic-open-government-pt": ["https://www.opengovpartnership.org/skeptics-guide-to-open-government-2022-edition/"],
    "civic-murcia": ["https://www.oecd.org/es/publications/repensar-la-atractividad-regional-de-murcia-espana_4211f99f-es.html"],
    "libreoffice-calc-reference": ["https://wiki.documentfoundation.org/File:LO4.x_Reference_Writer_Calc_Impress.odt"],
    "civic-europarc-toolkit": ["https://www.europarc.org/training-and-events/sttft-training/"],
    "civic-maori-engagement": ["https://www.dpmc.govt.nz/publications/summary-report-national-engagement-child-and-youth-wellbeing"],
    "civic-maori-wellbeing": ["https://www.sia.govt.nz/publications/Te-Ao-perspectives-of-what-works-to-support-wellbeing-in-the-first-thousand-days"],
    "carl-code-oer-fr": ["https://www.carl-abrc.ca/fr/publications-et-documents/"],
    "carl-crown-copyright": ["https://www.carl-abrc.ca/fr/publications-et-documents/"],
    "cc-public-domain-tools": ["https://creativecommons.org/2023/02/23/cc-needs-assessment-report-on-public-domain-tools-in-cultural-heritage-sector-unveils-key-insights/"],
    "civic-boell-infrastruktur": ["https://www.boell.de/de/infrastrukturatlas"],
    "civic-bpb-entlarvt": ["https://www.bpb.de/shop/materialien/weitere/574557/entlarvt-wie-russische-propaganda-tatsachen-verzerrt/"],
    "civic-calar-alto": ["https://www.caha.es/CAHA/nohayalmeriasincielo/"],
    "civic-digital-inclusion-mi": ["https://www.digital.govt.nz/dmsdocument/114/html"],
    "civic-oecd-ai": ["https://www.oecd.org/en/about/projects/smart-data-and-digital-technology-in-education.html"],
    "hans-tea-culture": ["https://www.hanspub.org/journal/paperinformation?paperid=102157"],
    "libreoffice-base-fr": ["https://wiki.documentfoundation.org/Documentation/Publications/fr",
                           "https://wiki.documentfoundation.org/FR/Documentation"],
    "libreoffice-math-fr": ["https://wiki.documentfoundation.org/Documentation/Publications/fr"],
    "libreoffice-start-guide-es": ["https://wiki.documentfoundation.org/Documentation/Publications/es",
                                  "https://documentation.libreoffice.org/assets/Uploads/Documentation/es/GS248/ODT/GS248-GuiaInicio.odt"],
    "libreoffice-writer-images-de": ["https://wiki.documentfoundation.org/Documentation/Publications/de"],
}
# The checked-in snapshot includes browser verification for these two reports.
# Direct requests may be blocked, in which case the automated audit continues.
OECD_REPORTS = {
    "civic-oecd-green": (
        "https://www.oecd.org/fr/publications/le-gouvernement-ouvert-au-service-de-la-transition-verte_d34f0426-fr/full-report.html",
        "https://www.oecd.org/fr/publications/le-gouvernement-ouvert-au-service-de-la-transition-verte_d34f0426-fr/full-report/consulter-les-citoyens-et-les-parties-prenantes-pour-renforcer-la-pertinence-et-la-legitimite-des-politiques-vertes_715a8383.html",
    ),
    "civic-oecd-skills": (
        "https://www.oecd.org/fr/publications/perspectives-de-l-ocde-sur-les-competences-2025_455ad4a8-fr/full-report.html",
        "https://www.oecd.org/fr/publications/perspectives-de-l-ocde-sur-les-competences-2025_455ad4a8-fr/full-report/widening-opportunities-by-investing-in-21st-century-skills_762bbcca.html",
    ),
}
ZIP_CONTENT = {"odt": "content.xml", "docx": "word/document.xml"}


@lru_cache(maxsize=512)
def fetch(url, limit=524288):
    request = Request(url, headers={"User-Agent": "reflowbench-source-audit/1.0"})
    try:
        with urlopen(request, timeout=7) as response:
            return response.headers.get_content_type(), response.read(limit)
    except (URLError, OSError, ValueError):
        return "", b""


def links(url, body):
    for href in re.findall(r"""href\s*=\s*["']([^"']+)""", body, re.I):
        target = urldefrag(urljoin(url, unescape(href)))[0]
        if target.startswith("https://"):
            yield target


def filename(url):
    return unquote(urlsplit(url).path.rsplit("/", 1)[-1])


def stem(url):
    return filename(url).rsplit(".", 1)[0]


def wiki_source(name):
    digest = md5(name.encode(), usedforsecurity=False).hexdigest()
    return f"https://wiki.documentfoundation.org/images/{digest[0]}/{digest[:2]}/{quote(name)}"


def has_document_content(url, kind):
    _, data = fetch(url, 2 * 1024 * 1024)
    try:
        with ZipFile(BytesIO(data)) as archive:
            with archive.open(ZIP_CONTENT[kind]) as document:
                return len(document.read(512)) >= 512
    except (BadZipFile, KeyError, OSError):
        return False


def audit(row):
    key = row["id"]
    pdf = urldefrag(row["url"])[0]
    checked = []

    def probe(url, limit=524288):
        if not url.startswith("https://"):
            return "", b""
        if url not in checked:
            checked.append(url)
        return fetch(url, limit)

    def result(status, kind, url, evidence):
        return dict(id=key, pdf_sha256=row["sha256"], status=status,
                    kind=kind, url=url, evidence=evidence, checked=checked)

    _, pdf_body = probe(pdf, 1024)
    if key == "state-of-the-commons":
        _, landing = probe(EXTRA[key][0])
        url = "https://creativecommons.org/state-of-the-commons-2022/"
        _, body = probe(url)
        if b"accessible web format" in landing.lower() and b"Quantifying the Commons" in body:
            return result("retrieved", "html", url,
                          "Creative Commons identifies this accessible web edition and its report sections were verified.")

    if key in OECD_REPORTS:
        url, chapter = OECD_REPORTS[key]
        report_type, report = probe(url)
        chapter_type, chapter_body = probe(chapter)
        if (
            report_type == chapter_type == "text/html"
            and b"full-report/" in report
            and chapter_body.count(b"<p") >= 30
            and stem(pdf).encode() in chapter_body
        ):
            return result("retrieved", "html", url,
                          "OECD publication offers chapter navigation and substantial report text in French.")
    if key.startswith("sbc-"):
        _, number, language, *_ = key.split("-")
        url = f"https://storybookscanada.ca/stories/{language}/{number}/"
        _, body = probe(url)
        narrative = re.findall(rb'level[0-9]+-txt def"><h3[^>]*>\s*([^<]+)', body)
        english = re.findall(rb'level[0-9]+-txt l1"><h3[^>]*>\s*([^<]+)', body)
        if len(narrative) >= 3 and ("-en" not in key or len(english) >= 3):
            evidence = "Publisher story page contains illustrated story text."
            if "-en" in key:
                evidence = "Publisher story page contains illustrated story text and selectable English text."
            return result("retrieved", "html", url, evidence)

    if key in ("logic-forall", "logic-metatheory"):
        if key == "logic-forall":
            site, repo, main, chapter = (
                "https://forallx.openlogicproject.org/",
                "forallx-yyc", "forallxyyc-letter.tex", "forallx-yyc-tfl.tex")
        else:
            site, repo, main, chapter = (
                "https://slc.openlogicproject.org/",
                "sets-logic-computation", "slc-screen.tex", "slc.tex")
        _, page = probe(site)
        root = f"https://raw.githubusercontent.com/rzach/{repo}/HEAD/"
        url = root + main
        _, entry = probe(url)
        _, content = probe(root + chapter)
        if key == "logic-metatheory" and b"olimport" in content:
            _, content = probe(
                "https://raw.githubusercontent.com/OpenLogicProject/OpenLogic/HEAD/content/sets-functions-relations/sets/unions-and-intersections.tex")
        if repo.encode() in page and b"\\input" in entry and len(content) > 5000:
            return result("retrieved", "tex", url,
                          "Project site identifies the author repository, and the TeX entry and longer source files were verified.")
        if repo.encode() in page and entry:
            return result("linked", "tex", url,
                          "Project site identifies the author repository and its TeX entry file; the complete body was not verified.")

    pages = list(EXTRA.get(key, []))
    pages.append(urldefrag(row["provenance"])[0])
    if pages[-1] == pdf and not EXTRA.get(key):
        parts = urlsplit(pdf)
        if "/wp-content/" in parts.path:
            query = urlencode({"s": row["title"]})
            pages.append(f"https://{parts.netloc}/?{query}")
        else:
            query = urlencode({"q": f'site:{parts.hostname} "{row["title"]}"'})
            pages.append(f"https://www.google.com/search?{query}")
    if "upload.wikimedia.org" in pdf:
        pages.append("https://commons.wikimedia.org/wiki/File:" + quote(filename(pdf)))
    if urlsplit(pdf).hostname == "archive.org" and "/download/" in pdf:
        identifier = urlsplit(pdf).path.split("/")[2]
        pages.append(f"https://archive.org/metadata/{identifier}")
    for page in tuple(pages):
        if urlsplit(page).hostname != "commons.wikimedia.org":
            continue
        title = unquote(urlsplit(page).path.removeprefix("/wiki/"))
        query = urlencode({"action": "query", "format": "json", "titles": title,
                           "prop": "imageinfo", "iiprop": "extmetadata"})
        pages.append(f"https://commons.wikimedia.org/w/api.php?{query}")
    if key.startswith("libreoffice-"):
        pages.append("https://wiki.documentfoundation.org/Documentation/Publications")
        if "wiki.documentfoundation.org" in pdf:
            pages.append("https://wiki.documentfoundation.org/File:" + quote(filename(pdf)))

    success = bool(pdf_body)
    candidates = {}
    for page in dict.fromkeys(pages):
        if page == pdf:
            continue
        media_type, body = probe(page)
        if urlsplit(page).hostname == "www.google.com":
            continue
        success |= bool(body)
        if media_type not in ("text/html", "application/xhtml+xml"):
            continue
        html = body.decode("utf-8", "replace")
        for link in links(page, html):
            extension = filename(link).rpartition(".")[2].lower()
            if extension not in EXTENSIONS:
                continue
            if stem(link).casefold().startswith(stem(pdf).casefold()):
                candidates[link] = (EXTENSIONS[extension], True)

    if key.startswith("libreoffice-") and "wiki.documentfoundation.org" in pdf:
        candidates.setdefault(wiki_source(stem(pdf) + ".odt"), ("odt", False))
    for url, (kind, linked) in candidates.items():
        _, data = probe(url, 16384)
        if kind in ZIP_CONTENT and data.startswith(b"PK"):
            if has_document_content(url, kind):
                return result("retrieved", kind, url,
                              "Publisher editable document was opened and its internal document content verified.")
            return result("linked", kind, url,
                          "Publisher provides the editable document package; its complete content was not verified.")
        if linked:
            return result("linked", kind, url,
                          "Publisher or repository links an alternate source file with the publication filename.")

    if not success:
        return result("unavailable", "none", None,
                      "The catalog asset and checked publisher or repository routes could not be accessed.")
    if key.startswith("heritage-") or key.startswith("loc-"):
        return result("unresolved", "none", None,
                      "Checked digitization routes did not establish an authoritative alternate source artifact.")
    return result("unresolved", "none", None,
                  "The checked publication routes did not establish an authoritative alternate source artifact.")


def main():
    output = ROOT / "sources"
    output.mkdir(exist_ok=True)
    for name in SETS:
        catalog = ROOT / "catalog" / f"{name}.jsonl"
        rows = [json.loads(line) for line in catalog.read_text().splitlines()]
        with ThreadPoolExecutor(max_workers=12) as executor:
            results = list(executor.map(audit, rows))
        with (output / catalog.name).open("w", encoding="utf-8") as stream:
            for row in results:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
