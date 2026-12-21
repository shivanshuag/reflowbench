"""Compare pinned publisher source prose with a pinned PDF text layer offline."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from .catalog import load_catalog
from .source_draft import (
    PDF_DOI, _extract_body, _local_name, _normalize, _prose_anchors,
    _publisher_doi, _text, _xml_article,
)

WIDTH = 8
BANDS = 5
# A small allowlist. Everything else is an explicit gap, including unknown macros.
PROSE_ENV = frozenset("""
    proof itemize enumerate description quote quotation theorem lemma proposition
    corollary definition example remark conjecture thm lemm lem prop corol coro
    exam rem ex defi defin rema theo exa dfn conj claim question fact
""".split())
TEX_TOKEN = re.compile(
    r"(?P<comment>%[^\n]*)|(?P<environment>\\(?P<direction>begin|end)\s*\{(?P<name>[^{}]+)\})|"
    r"(?P<math>\$\$|\$|\\\[|\\\()|(?P<command>\\(?:[a-zA-Z@]+\*?|[^\n]))|"
    r"(?P<group>[{}])|(?P<paragraph>\n[ \t]*\n)"
)
ALCO_DOI = re.compile(r"\b10\.5802/alco\.\d+\b", re.I)


def groups(text, start, delimiters="{["):
    """Consume contiguous balanced command arguments without interpreting them."""
    while True:
        opening = start
        while opening < len(text) and text[opening] in " \t\r\n":
            opening += 1
        if opening == len(text) or text[opening] not in delimiters:
            return start
        closing = {"{": "}", "[": "]"}[text[opening]]
        stack = [closing]
        cursor = opening + 1
        while cursor < len(text) and stack:
            char = text[cursor]
            if char == "\\":
                cursor += 2
                continue
            if char == stack[-1]:
                stack.pop()
            elif char == "{" or (char == "[" and stack[-1] == "]"):
                stack.append("}" if char == "{" else "]")
            cursor += 1
        start = cursor


def strip_tex_comments(text):
    # Replace comments with equal-length whitespace so line numbers stay stable.
    return re.sub(r"(?m)(?<!\\)((?:\\\\)*)%[^\n]*",
                  lambda m: m[1] + " " * (len(m[0]) - len(m[1])), text)


def tex_prose(text):
    """Return ordered literal prose units and located extraction gaps."""
    text = strip_tex_comments(text)
    starts = list(re.finditer(r"(?m)^\s*\\begin\{document\}", text))
    ends = list(re.finditer(r"(?m)^\s*\\end\{document\}", text))
    if len(starts) != 1 or len(ends) != 1 or starts[0].end() >= ends[0].start():
        raise ValueError("expected one bounded TeX document")
    start, end = starts[0].end(), ends[0].start()
    units, gaps = [], []
    newlines = [match.start() for match in re.finditer("\n", text)]

    def line(offset):
        return bisect_left(newlines, offset) + 1

    def prose(left, right):
        if text[left:right].strip():
            units.append((f"line:{line(left)}", [text[left:right]]))

    def gap(kind, left, right):
        gaps.append({"kind": kind, "location": f"line:{line(left)}", "end_line": line(right)})

    gap("tex-preamble", 0, start)
    cursor = start
    while match := TEX_TOKEN.search(text, cursor, end):
        prose(cursor, match.start())
        cursor = match.end()
        kind = match.lastgroup
        if match["environment"]:
            name = match["name"]
            if match["direction"] == "begin" and name not in PROSE_ENV:
                close = re.compile(r"\\(?P<direction>begin|end)\s*\{" + re.escape(name) + r"\}")
                depth = 1
                while depth and (marker := close.search(text, cursor, end)):
                    depth += 1 if marker["direction"] == "begin" else -1
                    cursor = marker.end()
                if depth:
                    cursor = end
                kind = f"tex-environment:{name}" if not depth else "tex-unclosed-environment"
            else:
                if match["direction"] == "begin":
                    cursor = groups(text, cursor, "[")
                kind = "tex-prose-environment-marker"
        elif match["math"]:
            delimiter = {"\\[": r"\]", "\\(": r"\)"}.get(match[0], match[0])
            close = re.compile(r"(?<!\\)(?:\\\\)*" + re.escape(delimiter)).search(text, cursor, end)
            cursor = close.end() if close else end
            kind = "tex-math" if close else "tex-unclosed-math"
        elif match["command"]:
            if match[0] in {r"\bibliography", r"\bibliographystyle", r"\appendix"}:
                # Appendix is a body transition and must not discard its prose.
                if match[0] != r"\appendix":
                    cursor = end
                    kind = "tex-bibliography-tail"
            elif match[0] in {r"\verb", r"\verb*"} and cursor < end:
                delimiter = text[cursor]
                close = text.find(delimiter, cursor + 1, end)
                cursor = close + 1 if close >= 0 else end
            else:
                cursor = min(end, groups(text, cursor))
            if kind != "tex-bibliography-tail":
                kind = "tex-external-input" if match[0] in {r"\input", r"\include"} else "tex-command"
        elif match["group"] == "{":
            cursor = min(end, groups(text, match.start(), "{"))
            kind = "tex-group"
        if kind != "paragraph":
            gap(kind, match.start(), cursor)
    prose(cursor, end)
    gap("tex-postamble", end, len(text))
    return units, gaps


def jats_prose(article):
    bodies = article.findall("./{*}body")
    if len(bodies) != 1 or not len(bodies[0]):
        raise ValueError("expected one nonempty JATS body")
    body, obligations = _extract_body(bodies[0])
    gaps = [{"kind": item["type"], "location": item["source"]["path"]} for item in obligations]
    gaps.extend({"kind": "jats-excluded-article-part", "location": _local_name(child)}
                for child in article if child is not bodies[0])

    def scan(node):
        if node.get("review"):
            gaps.append({"kind": "jats-unsupported:" + node["tag"], "location": node["source"]["path"]})
        for child in node.get("content", []):
            if isinstance(child, dict):
                scan(child)

    scan(body)
    return list(_prose_anchors(body)), gaps


def words(text):
    return tuple(_normalize(text).split())


def pdf_index(pages):
    tokens, ends = [], []
    for page in pages:
        tokens.extend(words(page))
        ends.append(len(tokens))
    return tokens, ends


def unique_chain(hits):
    """Pick a maximum-length ordered chain of disjoint fixed-width PDF windows."""
    tails, indices, previous = [], [], []
    for index, position in enumerate(hits):
        length = bisect_right(tails, position - WIDTH)
        previous.append(indices[length - 1] if length else None)
        if length == len(tails):
            tails.append(position)
            indices.append(index)
        elif position < tails[length]:
            tails[length] = position
            indices[length] = index
    chain = set()
    index = indices[-1] if indices else None
    while index is not None:
        chain.add(index)
        index = previous[index]
    return chain


def align_prose(units, pages):
    """Record all disjoint source samples and uniquely ordered PDF matches."""
    pdf, ends = pdf_index(pages)
    samples = []
    source_spans = []
    short_words = 0
    unit_report = []
    for unit_index, (location, parts) in enumerate(units):
        band = min(BANDS - 1, BANDS * unit_index // len(units))
        count = 0
        for part in parts:
            tokens = words(part)
            source_spans.append(tokens)
            for start in range(0, len(tokens) - WIDTH + 1, WIDTH):
                samples.append((unit_index, band, tokens[start:start + WIDTH]))
                count += 1
            short_words += len(tokens) % WIDTH
        unit_report.append({"location": location, "band": band + 1, "sample_count": count})

    sampled_windows = {sample[2] for sample in samples}
    frequencies = Counter()
    for span in source_spans:
        for start in range(len(span) - WIDTH + 1):
            window = span[start:start + WIDTH]
            if window in sampled_windows:
                frequencies[window] += 1
    positions = defaultdict(list)
    for start in range(len(pdf) - WIDTH + 1):
        window = tuple(pdf[start:start + WIDTH])
        if window in frequencies:
            positions[window].append(start)

    unique = [(index, positions[window][0]) for index, (_, _, window) in enumerate(samples)
              if frequencies[window] == 1 and len(positions[window]) == 1]
    chain = {unique[index][0] for index in unique_chain([position for _, position in unique])}
    bands = [Counter() for _ in range(BANDS)]
    counts = Counter()
    matched_pages = set()
    matched_positions = []
    evidence = []
    for index, (unit, band, window) in enumerate(samples):
        hits = positions[window]
        if not hits:
            status = "absent"
        elif len(hits) != 1 or frequencies[window] != 1:
            status = "ambiguous"
        elif index in chain:
            status = "ordered"
        else:
            status = "out_of_order"
        locations = [{"page": bisect_right(ends, hit) + 1,
                      "page_word": hit - (ends[bisect_right(ends, hit) - 1] if bisect_right(ends, hit) else 0) + 1,
                      "end_page": bisect_right(ends, hit + WIDTH - 1) + 1} for hit in hits]
        if status == "ordered":
            matched_positions.append(hits[0])
            matched_pages.update(range(locations[0]["page"], locations[0]["end_page"] + 1))
        bands[band][status] += 1
        counts[status] += 1
        evidence.append({"unit": unit + 1, "tokens": list(window), "status": status, "pdf": locations})

    flags = []
    if any(band["ordered"] < 3 or 2 * band["ordered"] < band.total() for band in bands):
        flags.append("sparse_source_band")
    if len(matched_pages) < min(3, len(pages)) or len(matched_pages) * 2 < len(pages):
        flags.append("sparse_pdf_pages")
    if counts["out_of_order"]:
        flags.append("order_conflicts")
    if counts["ambiguous"]:
        flags.append("ambiguous_samples")
    if counts["absent"]:
        flags.append("absent_samples")
    summary = {
        "status": "insufficient_distributed_evidence" if any(flag.startswith("sparse_") for flag in flags)
                  else "distributed_prose_evidence",
        "flags": flags, "counts": dict(sorted(counts.items())),
        "bands": [dict(sorted(band.items())) for band in bands],
        "unsampled_source_words": short_words, "source_units": len(units),
        "unsampled_source_units": sum(not unit["sample_count"] for unit in unit_report),
        "pdf_pages_with_ordered_matches": len(matched_pages), "pdf_pages": len(pages),
        "pdf_words_outside_ordered_windows": len(pdf) - WIDTH * len(chain),
    }
    if matched_positions:
        boundaries = list(zip(matched_positions, matched_positions[1:]))
        gap = max((right - left - WIDTH for left, right in boundaries), default=0)
        summary["pdf_word_gaps"] = {
            "before": matched_positions[0], "largest_between": gap,
            "after": len(pdf) - matched_positions[-1] - WIDTH,
        }
    return summary, {"units": unit_report, "samples": evidence,
                     "pdf_pages_without_ordered_matches": sorted(set(range(1, len(pages) + 1)) - matched_pages)}


def legacy_misses(units, pages, alternatives):
    """Reproduce the original JATS misses and try isolated extraction diagnostics."""
    primary = " " + " ".join(map(_normalize, pages)) + " "
    sorted_text = " " + " ".join(map(_normalize, alternatives)) + " "
    joined = " " + " ".join(_normalize(re.sub(r"(?<=\w)[‐‑–-]\s*\n\s*(?=\w)", "", page))
                            for page in pages) + " "
    cursor = 0
    primary_words = primary.split()
    triples = defaultdict(list)
    for start in range(len(primary_words) - 2):
        triples[tuple(primary_words[start:start + 3])].append(start)
    outcomes = []
    for path, parts in units:
        tokens = max(map(words, parts), key=len)
        if len(tokens) < 8:
            continue
        anchors = [tokens[:12]]
        if len(tokens) > 24:
            anchors.append(tokens[-12:])
        for index, anchor in enumerate(anchors, 1):
            needle = " " + " ".join(anchor) + " "
            position = primary.find(needle, max(0, cursor - 1))
            if position >= 0:
                cursor = position + len(needle)
                continue
            if needle in primary:
                cause = "earlier_text_layer_hit"
            elif needle in sorted_text:
                cause = "alternate_text_order_hit"
            elif needle in joined:
                cause = "alternate_hyphen_join_hit"
            else:
                pivot = len(anchor) // 2
                left = " " + " ".join(anchor[:pivot]) + " "
                right = " " + " ".join(anchor[pivot:]) + " "
                # Both halves must occur locally for a split to be plausible.
                cause = "unresolved_in_text_layer"
                at = primary.find(left)
                while at >= 0:
                    following = primary.find(right, at + len(left) - 1, at + len(left) + 150)
                    if following >= 0:
                        cause = "nearby_fragments_possible_interruption"
                        break
                    at = primary.find(left, at + 1)
            if cause == "unresolved_in_text_layer" and near_window(anchor, primary_words, triples):
                cause = "near_text_variant"
            outcomes.append({"location": path, "anchor_index": index, "classification": cause,
                             "tokens": list(anchor)})
    return outcomes


def near_window(anchor, pdf_words, triples):
    """Look for an exact prefix and suffix separated by one short token variant."""
    minimum_equal = (3 * len(anchor) + 3) // 4
    starts = set(triples[anchor[:3]])
    for end in triples[anchor[-3:]]:
        starts.update(end - len(anchor) + 3 + shift for shift in range(-2, 3))
    for start in starts:
        if start < 0:
            continue
        for width in range(len(anchor) - 2, len(anchor) + 3):
            trial = pdf_words[start:start + width]
            if len(trial) != width:
                continue
            prefix = 0
            while prefix < min(width, len(anchor)) and anchor[prefix] == trial[prefix]:
                prefix += 1
            suffix = 0
            while suffix < min(width, len(anchor)) - prefix and anchor[-1 - suffix] == trial[-1 - suffix]:
                suffix += 1
            equal = prefix + suffix
            if equal >= minimum_equal and max(width, len(anchor)) - equal <= 2:
                return True
    return False


def verify_digest(data, expected, name):
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"{name} SHA-256 does not match the pin")


def title_key(title):
    title = re.sub(r"\\texorpdfstring\{((?:[^{}]|\{[^{}]*\})*)\}\{[^{}]*\}", r"\1", title)
    title = re.sub(r"\\(?:mathrm|text|emph|mathbf)\b", "", title)
    return "".join(char for char in title.casefold() if char.isalnum())


def candidate_result(row, inventory, pin, pdf, source):
    import pymupdf

    candidate = row["id"]
    jats = candidate.startswith("plos-one-")
    source_kind = "jats" if jats else "tex"
    source_hash = pin[f"{source_kind}_sha256"]
    if (pin["pdf_sha256"] != row["sha256"] or
            (inventory["id"], inventory["pdf_sha256"], inventory["status"], inventory["kind"])
            != (candidate, row["sha256"], "retrieved", source_kind)):
        raise ValueError("catalog, inventory, and pilot pins disagree")
    verify_digest(pdf, row["sha256"], "PDF")
    verify_digest(source, source_hash, "source")
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        pages = [page.get_text() for page in document]
        alternatives = [page.get_text(sort=True) for page in document] if jats else []
        pdf_title = (document.metadata or {}).get("title", "")
    if not pages:
        raise ValueError("expected a nonempty PDF")
    if jats:
        doi = _publisher_doi(row["url"], "/plosone/article/file", "printable")
        article, source_doi = _xml_article(source)
        identities = (
            _publisher_doi(row["provenance"], "/plosone/article"),
            _publisher_doi(inventory["url"], "/plosone/article/file", "manuscript"),
            pin["doi"], source_doi,
        )
        if any(value != doi for value in identities) or set(map(str.lower, PDF_DOI.findall(pages[0]))) != {doi}:
            raise ValueError("PLOS DOI identity check failed")
        source_title = _text(article.find("./{*}front/{*}article-meta/{*}title-group/{*}article-title"))
        units, gaps = jats_prose(article)
    else:
        number = re.fullmatch(r"alco-(\d+)", candidate)
        if not number:
            raise ValueError("expected an ALCO candidate")
        doi = f"10.5802/alco.{number[1]}"
        base = "https://alco.centre-mersenne.org"
        route = rf"{re.escape(base)}/article/{re.escape(doi)}/file/src/tex/ALCO_[A-Za-z0-9_]+\.tex"
        if (row["url"] != f"{base}/item/{doi}.pdf" or row["provenance"] != f"{base}/item/{doi}/"
                or not re.fullmatch(route, inventory["url"])
                or set(map(str.lower, ALCO_DOI.findall(pages[0]))) != {doi}):
            raise ValueError("ALCO DOI identity check failed")
        tex = source.decode("utf-8")
        comment_free = strip_tex_comments(tex)
        title = re.search(r"(?m)^\s*\\title\s*(?:\[[^\]]*\]\s*)?\{", comment_free)
        title_end = groups(comment_free, title.end() - 1, "{") if title else 0
        source_title = comment_free[title.end():title_end - 1] if title else ""
        units, gaps = tex_prose(tex)

    catalog_title = title_key(row["title"])
    identity = {
        "doi_agrees": True,
        "source_title_agrees": bool(catalog_title) and title_key(source_title) == catalog_title,
        "pdf_metadata_title_agrees": bool(catalog_title) and title_key(pdf_title) == catalog_title,
        "pdf_first_page_title_seen": bool(catalog_title) and catalog_title in title_key(pages[0]),
    }
    summary, local = align_prose(units, pages)
    gap_counts = Counter(gap["kind"].split(":", 1)[0] for gap in gaps)
    summary.update({"id": candidate, "pdf_sha256": row["sha256"], "source_sha256": source_hash,
                    "source_kind": source_kind, "identity": identity, "review": "required",
                    "extraction_gaps": dict(sorted(gap_counts.items()))})
    if not identity["source_title_agrees"] or not (
        identity["pdf_metadata_title_agrees"] or identity["pdf_first_page_title_seen"]
    ):
        summary["flags"].append("title_check_incomplete")
        summary["status"] = "identity_needs_review"
    if gaps:
        summary["flags"].append("excluded_or_skipped_source_content")
    local.update({"source_gaps": gaps})
    if jats:
        misses = legacy_misses(units, pages, alternatives)
        counts = Counter(miss["classification"] for miss in misses)
        expected = pin["prose_diagnostics"]
        if len(misses) != expected.get("not_found", 0) + expected.get("found_before_previous_anchor", 0):
            raise ValueError("legacy miss count differs from the pilot")
        summary["legacy_anchor_misses"] = dict(sorted(counts.items()))
        local["legacy_anchor_misses"] = misses
    return summary, local


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    for kind in ("pdf", "xml", "tex", "details"):
        parser.add_argument(f"--{kind}-dir", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    args = parser.parse_args(argv)
    root = args.root
    catalog = {row["id"]: row for row in load_catalog([root / "corpus/catalog/papers.jsonl"])}
    inventory = {row["id"]: row for row in map(json.loads, (root / "corpus/sources/papers.jsonl").read_text().splitlines())}
    jats_pins = json.loads((root / "docs/source-draft-pilot.json").read_text())["drafts"]
    tex_pins = json.loads((root / "docs/tex-evidence-pilot.json").read_text())
    pins = {row["candidate_id"]: (row, args.xml_dir, "xml") for row in jats_pins}
    pins.update({row["id"]: (row, args.tex_dir, "tex") for row in tex_pins})
    args.details_dir.mkdir(parents=True, exist_ok=True)
    summaries = []
    for candidate, (pin, directory, suffix) in sorted(pins.items()):
        try:
            summary, details = candidate_result(
                catalog[candidate], inventory[candidate], pin,
                (args.pdf_dir / f"{candidate}.pdf").read_bytes(),
                (directory / f"{candidate}.{suffix}").read_bytes(),
            )
        except (OSError, ValueError) as error:
            parser.exit(2, f"{candidate}: {error}\n")
        summaries.append(summary)
        (args.details_dir / f"{candidate}.json").write_text(
            json.dumps({"summary": summary, **details}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    # One compact JSON object per candidate in a regular JSON document.
    rows = ",\n".join("    " + json.dumps(summary) for summary in summaries)
    args.summary.write_text('{\n  "format_version": 1,\n  "candidates": [\n' + rows + '\n  ]\n}\n',
                            encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
