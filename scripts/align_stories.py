#!/usr/bin/env python3
"""Audit the saved Storybooks Canada HTML, draft packs and bilingual PDFs."""

from collections import Counter
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
from unicodedata import category, normalize

from reflowbench.editorial import load_plan

STORIES = ("sbc-0087-ar-en", "sbc-0302-fa-en")
PAGE = re.compile(r'<div\b[^>]*\bid="(text\d+|colophon)"')
HEADING = re.compile(r'class="[^"]*\blevel1-txt (def|l1|l2)"><h3\b[^>]*>([^<]*)</h3>')
IMAGE = re.compile(r'<img\b[^>]*\bsrc="[^"]*/(\d+)\.jpg"[^>]*>')


def digest(value):
    return sha256(value if isinstance(value, bytes) else value.encode()).hexdigest()


def inventory(value, kind):
    return dict(sorted(Counter(f"U+{ord(char):04X}" for char in value
                               if category(char) == kind).items()))


def compare(publisher, draft):
    nfc_publisher, nfc_draft = (normalize("NFC", text) for text in (publisher, draft))
    return {
        "exact": publisher == draft,
        "nfc": nfc_publisher == nfc_draft,
        "nfc_without_format_marks": (
            ''.join(c for c in nfc_publisher if category(c) != "Cf")
            == ''.join(c for c in nfc_draft if category(c) != "Cf")
        ),
        "publisher_format_marks": inventory(publisher, "Cf"),
        "draft_format_marks": inventory(draft, "Cf"),
        "publisher_sha256": digest(publisher),
        "draft_sha256": digest(draft),
    }


def html_pages(html):
    markers = list(PAGE.finditer(html))
    pages = {}
    excluded = []
    for marker, next_marker in zip(markers, markers[1:]):
        number = int(marker[1][4:])
        if number == 1:
            continue
        section = html[marker.start():next_marker.start()]
        headings = [(role, unescape(value).strip()) for role, value in HEADING.findall(section)]
        if [role for role, _ in headings] != ["def", "l1", "l2"]:
            raise ValueError(f"HTML page {number} has unexpected passage roles or order")
        images = list(IMAGE.finditer(section))
        if number in pages or len(images) != 1 or int(images[0][1]) != number:
            raise ValueError(f"HTML page {number} has a duplicate anchor or mismatched illustration ID")
        pages[number] = tuple(value for _, value in headings[:2])
        excluded += [
            {"page": number, "scope": "French passage", "sha256": digest(headings[2][1])},
            {"page": number, "scope": "illustration tag including alt text", "sha256": digest(images[0][0])},
        ]
    if not markers or markers[0][1] != "text01" or markers[-1][1] != "colophon":
        raise ValueError("Expected HTML cover and colophon boundaries")
    excluded += [
        {"scope": "HTML prefix, cover and surrounding interface", "sha256": digest(html[:markers[1].start()])},
        {"scope": "HTML colophon and following interface", "sha256": digest(html[markers[-1].start():])},
    ]
    return pages, excluded


def page_checks(publisher, draft):
    if len(publisher) != 2 or len(draft) != 2:
        raise ValueError("Expected original followed by English")
    return {role: compare(source, local) for role, source, local in
            zip(("original", "english"), publisher, draft, strict=True)}


def pdf_check(page, publisher, draft, number):
    text = page.get_text()
    original, separator, remainder = text.partition("•••")
    lines = remainder.strip().splitlines()
    anchor = bool(separator and lines and lines[-1].strip() == str(number))
    english = " ".join(line.strip() for line in lines[:-1]) if anchor else None
    return {
        "text_sha256": digest(text),
        "printed_page_number_matches": anchor,
        "english_matches_publisher_after_line_join": english == publisher[1],
        "english_matches_draft_after_line_join": english == draft[1],
        "original_exact_after_line_join": " ".join(original.split()) == publisher[0],
        "original_control_codes": inventory(original.replace("\n", ""), "Cc"),
        "original_presentation_forms": sum(
            0xFB50 <= ord(c) <= 0xFDFF or 0xFE70 <= ord(c) <= 0xFEFF for c in original
        ),
    }


def audit(story, html_dir, draft_dir, pdf_dir):
    import pymupdf

    html = (html_dir / f"{story}.html").read_bytes()
    pack = draft_dir / story
    reference, plan_bytes, evidence_bytes = (
        (pack / name).read_bytes() for name in ("reference.txt", "plan.json", "evidence.json")
    )
    plan, evidence = map(json.loads, (plan_bytes, evidence_bytes))
    pdf = (pdf_dir / f"{story}.pdf").read_bytes()
    load_plan(reference, plan, pdf)
    if (evidence["source"]["sha256"] != digest(pdf)
            or evidence["editorial"]["plan_sha256"] != digest(plan_bytes)
            or evidence["transcription"]["reference_sha256"] != digest(reference)):
        raise ValueError(f"{story} has inconsistent evidence hashes")

    publisher, html_excluded = html_pages(html.decode())
    text = reference.decode()
    draft_excluded = []
    draft = {}
    draft_ids = []
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        expected = list(range(2, document.page_count))
        if list(publisher) != expected or evidence["source"]["page_count"] != document.page_count:
            raise ValueError(f"{story} has inconsistent story pages")
        for element in plan["elements"]:
            number = element["page"]
            value = text[element["start"]:element["end"]]
            if number in expected and element["disposition"] == "retain":
                draft.setdefault(number, []).append(value.strip("\n"))
                draft_ids.append(element["id"])
            else:
                draft_excluded.append({
                    "page": number, "region": element["id"], "sha256": digest(value),
                    "scope": ("cover" if number == 1 else "colophon" if number not in expected
                              else element["disposition"]),
                })
        target = evidence["editorial"]["target_order"]
        if list(draft) != expected or draft_ids != [identifier for identifier in target if identifier in draft_ids]:
            raise ValueError(f"{story} has inconsistent draft page or target order")
        checks = [{
            "page": number,
            "passages": page_checks(publisher[number], draft[number]),
            "matching_html_pair_pages_nfc": [
                other for other, passages in publisher.items()
                if all(check["nfc"] for check in page_checks(passages, draft[number]).values())
            ],
            "pdf_text_layer": pdf_check(document[number - 1], publisher[number], draft[number], number),
        } for number in expected]
    return {
        "id": story, "input_sha256": {
            "html": digest(html), "reference": digest(reference), "plan": digest(plan_bytes),
            "evidence": digest(evidence_bytes), "pdf": digest(pdf),
        },
        "pages": checks, "html_excluded": html_excluded, "draft_excluded": draft_excluded,
    }


if __name__ == "__main__":
    import argparse

    import pymupdf

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html-dir", type=Path, required=True)
    parser.add_argument("--draft-dir", type=Path, required=True)
    parser.add_argument("--pdf-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps({"pdf_extractor_version": pymupdf.VersionBind,
                      "stories": [audit(story, args.html_dir, args.draft_dir, args.pdf_dir)
                                  for story in STORIES]}, indent=2))
