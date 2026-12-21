"""Measure editorial text occurrences against a pinned six-layer reference."""

import argparse
from collections import Counter
from pathlib import Path
import re
import unicodedata
import xml.etree.ElementTree as ET
from zipfile import BadZipFile

from .epub import _text
from .layer_reference import verify_frozen
from .semantic_reference import require
from .semantic_score import _read

TEXT_FORMS = {"text", "heading", "list", "caption", "note", "metadata", "accessible-text"}
OTHER_KINDS = {"inline-math", "display-math", "noteref", "table", "figure"}
TIERS = ("minor", "major", "critical")
NORMALIZATIONS = {"unicode-normalization", "soft-hyphen-removal",
                  "line-wrap-adjustment", "whitespace-normalization"}
WRAPS = re.compile(r"[^\S\r\n]*[\r\n]+[\t \r\n]*")
WHITESPACE = re.compile(r"\s+")
SOFT_WRAP = re.compile(r"\u00ad[\t ]*[\r\n]+[\t \r\n]*")
TEXT_SCOPES = {"text", "repetition", "visibility", "typography", "reflow", "special"}


def canonical_units(units):
    """Compose canonical clusters and preserve their original character spans."""
    cluster = []
    for char, start, end in units:
        if cluster and not unicodedata.combining(char):
            prefix = "".join(item[0] for item in cluster)
            composed = unicodedata.normalize("NFC", prefix)
            if unicodedata.normalize("NFC", composed + char) == composed + char:
                yield composed, cluster[0][1], cluster[-1][2]
                cluster.clear()
        cluster.append((char, start, end))
    if cluster:
        yield unicodedata.normalize("NFC", "".join(item[0] for item in cluster)), cluster[0][1], cluster[-1][2]


def normalized(value, allowed):
    removed = set()
    if "soft-hyphen-removal" in allowed:
        removed.update(i for i, char in enumerate(value) if char == "\u00ad")
        if "line-wrap-adjustment" in allowed:
            for match in SOFT_WRAP.finditer(value):
                removed.update(range(*match.span()))
    units = [(char, i, i + 1) for i, char in enumerate(value) if i not in removed]
    if "unicode-normalization" in allowed:
        units = [(char, start, end) for cluster, start, end in canonical_units(units)
                 for char in cluster]
    pattern = (WHITESPACE if "whitespace-normalization" in allowed else
               WRAPS if "line-wrap-adjustment" in allowed else None)
    if pattern:
        pieces = []
        cursor = 0
        for match in pattern.finditer("".join(char for char, _, _ in units)):
            start, end = match.span()
            pieces.extend(units[cursor:start])
            pieces.append((" ", units[start][1], units[end - 1][2]))
            cursor = end
        units = pieces + units[cursor:]
    return "".join(char for char, _, _ in units), units


def word_character(char):
    return char == "_" or char.isalnum() or unicodedata.category(char).startswith("M")


def occurrences(values, pattern, *, boundaries=False):
    for index, (value, units) in enumerate(values):
        for match in pattern.finditer(value):
            start, end = match.span(1)
            if boundaries and ((start and word_character(value[start - 1]) and
                                word_character(value[start])) or
                               (end < len(value) and word_character(value[end]) and
                                word_character(value[end - 1]))):
                continue
            yield index, units[start][1], units[end - 1][2]


def tier_counts():
    return {tier: dict(expected=0, matched=0, missing=0,
                       surplus_candidates=0, excluded_candidates=0) for tier in TIERS}


def claim(occupied, span):
    document, start, end = span
    if any(occupied[document][start:end]):
        return False
    occupied[document][start:end] = b"\1" * (end - start)
    return True


def measure(spine, rows, exclusions, licensed):
    result = tier_counts()
    occupied = [bytearray(len(value)) for value in spine]
    cache = {}
    surplus = []
    for needle, quota, tier, policy in rows:
        allowed = policy if licensed else frozenset()
        if allowed not in cache:
            cache[allowed] = [normalized(value, allowed) for value in spine]
        text, _ = normalized(needle, allowed)
        counts = result[tier]
        counts["expected"] += quota
        matched = 0
        if text and text.strip():
            for span in occurrences(cache[allowed], re.compile(r"(?=(" + re.escape(text) + r"))"),
                                    boundaries=True):
                if matched == quota:
                    surplus.append((tier, span))
                elif claim(occupied, span):
                    matched += 1
        counts["matched"] += matched
        counts["missing"] += quota - matched

    # Furniture is identified conservatively by complete DOM text lines.
    for needle, tier in exclusions:
        exact = cache.get(frozenset())
        if exact is None:
            exact = cache[frozenset()] = [normalized(value, ()) for value in spine]
        pattern = re.compile(r"(?m)^([\t ]*" + re.escape(needle) + r"[\t ]*)$")
        for span in occurrences(exact, pattern):
            if claim(occupied, span):
                result[tier]["excluded_candidates"] += 1
    for tier, span in surplus:
        if claim(occupied, span):
            result[tier]["surplus_candidates"] += 1
    return {"by_severity": result}


def obligations(graph, policies):
    rows, exclusions = [], []
    unavailable = Counter()
    for node in graph["nodes"]:
        policy = policies[node["id"]]
        text, quota, tier = node.get("text", ""), policy["occurrences"], policy["severity"]
        if node["kind"] in OTHER_KINDS:
            continue
        if not text.strip():
            unavailable["missing_reference_text"] += max(quota, 1)
        elif quota == 0:
            exclusions.append((text, tier))
        elif TEXT_FORMS.intersection(policy["representations"]):
            allowed = frozenset(NORMALIZATIONS.intersection(policy["transforms"]))
            rows.append((text, quota, tier, allowed))
        else:
            unavailable["unsupported_representation"] += quota
    rows.sort(key=lambda row: (-len(row[0]), len(row[3]), -TIERS.index(row[2])))
    return rows, exclusions, dict(unavailable)


def score_epub(path, rows, exclusions):
    roots, _ = _read(path)
    spine = ["".join(_text(body)) for body in roots.values()]
    return {name: measure(spine, rows, exclusions, licensed)
            for name, licensed in (("strict", False), ("licensed", True))}


def run(args):
    from scripts.semantic_pilot import TOOLS, bind_output, checked_json, matrix_documents

    freeze = checked_json(args.root / "freeze.json", args.freeze_sha256, "Layer freeze")
    require(freeze == verify_frozen(args.root, args.semantic_root, args.pdf_root, args.packs_root),
            "Layer freeze changed during verification")
    seal = checked_json(args.root / "seal.json", freeze["seal_sha256"], "Layer seal")
    semantic = checked_json(args.semantic_root / "freeze.json", seal["semantic_freeze_sha256"],
                            "Semantic freeze")
    matrix, matrix_hash = matrix_documents(args.matrix)
    documents = {}
    for identifier, pins in sorted(freeze["documents"].items()):
        expected = matrix[identifier]
        graph = checked_json(args.semantic_root / "final" / f"{identifier}.json",
                             pins["graph_sha256"], "Graph")
        overlay = checked_json(args.root / "final" / f"{identifier}.json",
                               pins["final_sha256"], "Overlay")
        sources = expected["source_sha256"]
        base = semantic["documents"][identifier]
        require(all(sources[key] == base[f"{key}_sha256"]
                    for key in ("pdf", "reference", "plan", "evidence")), "Matrix source pins")
        rows, exclusions, unavailable = obligations(graph, overlay["policies"])
        scopes = set(TEXT_SCOPES) | {"language"}
        kinds = {node["kind"] for node in graph["nodes"]}
        for category, relevant in {
            "metadata": {"metadata"}, "headings": {"title", "heading", "subtitle"},
            "lists": {"list-item", "fact-list", "list"}, "notes": {"note", "footnote", "endnote"},
        }.items():
            if kinds & relevant:
                scopes.add(category)
        blocked = sorted(scopes.intersection(pins["blocked_categories"]))
        provisional = bool(blocked or any(pins["semantic_deferred"].values()))
        bucket = "provisional" if provisional else "verified"
        tools = {}
        for tool in TOOLS:
            folder = args.output_root / tool
            artifact = expected["tools"][tool]["artifact"]
            epub, _ = bind_output(folder, identifier, artifact)
            record = {"artifact": artifact, "score_status": artifact["status"],
                      "verified": {}, "provisional": {}}
            tools[tool] = record
            if artifact["status"] != "returned":
                continue
            try:
                record[bucket] = score_epub(epub, rows, exclusions)
                record["score_status"] = bucket
            except (BadZipFile, ET.ParseError, KeyError, TypeError, ValueError):
                record["score_status"] = "unreadable_epub"
            bind_output(folder, identifier, artifact)
        documents[identifier] = {
            "pdf_sha256": pins["pdf_sha256"], "graph_sha256": pins["graph_sha256"],
            "overlay_sha256": pins["final_sha256"], "blocked_categories": blocked,
            "semantic_deferred": pins["semantic_deferred"], "unavailable": unavailable,
            "tools": tools,
        }
    return {"version": 1, "official": False, "freeze_sha256": args.freeze_sha256,
            "matrix_sha256": matrix_hash, "documents": documents}


def main(argv=None):
    from scripts.reviewed_comparison import write_new

    parser = argparse.ArgumentParser(description=__doc__)
    paths = {"root": "work/layers5", "semantic-root": "work/semantic5",
             "pdf-root": "work/review-02/candidates/pdfs", "packs-root": "work/pilot50/packs",
             "matrix": "docs/matrix50.json", "output-root": "work/pilot50"}
    for flag, default in paths.items():
        parser.add_argument(f"--{flag}", type=Path, default=Path(default))
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    write_new(args.out, run(args))


if __name__ == "__main__":
    main()
