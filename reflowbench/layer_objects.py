"""Score object and callout obligations in frozen six-layer references."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import unicodedata

from .epub import _label, _tag, _value
from .layer_reference import REQUIRED_KINDS, verify_frozen
from .math_quality import AXES, compare
from .object_fidelity import DIMENSIONS, _category, _read_json, _reviews, _sha256, score_object_fidelity
from .semantic_reference import require
from .semantic_score import Spine, _block, _flat, _href, _read

TOOLS = ("calibre", "vermicell", "pymupdf")
CATEGORIES = ("math", "tables", "figures", "crossrefs")
OUTCOMES = {True: "pass", False: "fail", None: "unassessed", "not_applicable": "not_applicable"}
MATH_AXES = (*AXES, "native_math")
CALL_AXES = ("source_and_label", "link_integrity", "target_semantics")


def normalized(text):
    return _label(unicodedata.normalize("NFKC", text).replace("\u00ad", "")).casefold()


def call_label(text):
    return re.sub(r"[^\w*]+", "", normalized(text))


def tally(rows, dimensions):
    result = {}
    for dimension in dimensions:
        counts = Counter(OUTCOMES[row.get(dimension)] for row in rows)
        result[dimension] = {
            **{status: counts[status] for status in OUTCOMES.values()},
            "denominator": counts["pass"] + counts["fail"],
        }
    return {"obligations": len(rows), "dimensions": result}


def destination_keys(node, graph):
    return {normalized(text) for text in [
        node.get("text", ""), node.get("equivalent", ""),
        *(graph[caption]["text"] for caption in node.get("captions", [])),
    ] if normalized(text)}


def target_matches(spine, destination, keys, known, expected, kind):
    """Use destination-local evidence, even when EPUB IDs match source IDs."""
    if not keys:
        return None
    if destination is None:
        return False
    containers = {"figure", "table", "aside", "li", "p", "blockquote", "section", "div", "body"}
    for current in spine.ancestors(destination):
        tag = _tag(current)
        if tag == "body":
            return None
        skip = {child for child in current.iter() if child.get("role") == "doc-backlink"}
        text = normalized(_flat(current, skip))
        alternatives = {text}
        if kind == "note-callout":
            alternatives.update(re.sub(r"^[\[\s]*[\d*]+[\].\s:)]*", "", s) for s in [text])
        if kind in {"figure-callout", "table-callout"}:
            alternatives.update(normalized(_value(child)) for child in current
                                if _tag(child) in {"caption", "figcaption"})
        if kind == "equation-callout":
            alternatives.add(re.sub(r"\(\s*\d+\s*\)$", "", text).strip())
        for child in current.iter():
            if _tag(child) in {"img", "svg"} and child in spine.path:
                alternatives.add(normalized(child.get("alt", "") or child.get("aria-label", "")))
        identified = set().union(*(known.get(key, set()) for key in alternatives))
        if identified:
            if expected not in identified:
                return False
            if identified != {expected}:
                return None
            if current is not destination:
                # A local wrapper can bind an empty marker or a label, but a
                # link to another substantive child is not a link to the object.
                fragment = normalized(_value(destination))
                if fragment and fragment not in keys:
                    return None
            return True
        if tag in containers and text:
            # Allow a paragraph label inside a typed destination, but do not
            # use the text of an arbitrary higher-level section as identity.
            parent = spine.parent[current]
            if parent is None or _tag(parent) not in {"figure", "table", "aside", "li"}:
                return None
    return None


def source_candidates(spine, links, source, graph, label):
    anchor = graph.get(source.get("anchor"), source) if source["kind"] == "noteref" else source
    expected = normalized(anchor.get("text", ""))
    if not expected:
        return None
    matches = []
    for element in links:
        if call_label(_value(element)) != label:
            continue
        block = _block(spine, element)
        observed = normalized(_value(block)) if block is not None else ""
        if observed and _tag(block) != "body" and expected == observed:
            matches.append(element)
            continue
        if source["kind"] == "noteref" and block is not None:
            # The source paragraph omits note markers. Remove the selected
            # marker at its DOM position, preserving all other text.
            body = "".join(word for node, word in spine.events[spine.start[block]:spine.end[block]]
                           if not spine.inside(node, element))
            if normalized(body) == expected:
                matches.append(element)
    return matches if len({_block(spine, link) for link in matches}) <= 1 else None


def score_callouts(epub, graph, relations):
    roots, _ = _read(epub)
    spine = Spine(roots)
    links = [node for node in spine.path if _tag(node) == "a" and node.get("href")]
    graph = {node["id"]: node for node in graph["nodes"]}
    groups = defaultdict(list)
    known = defaultdict(set)
    keys = {}
    for row in relations:
        if row["kind"].endswith("-callout"):
            group = row["source"], call_label(row.get("label", ""))
            groups[group].append(row)
            keys[row["target"]] = destination_keys(graph[row["target"]], graph)
            for key in keys[row["target"]]:
                known[key].add(row["target"])
    # A callout can wrongly point to an object that has no incoming relation.
    for node in graph.values():
        if node["kind"] in {"figure", "table", "display-math", "bibliography-entry", "note", "affiliation"}:
            for key in destination_keys(node, graph):
                known[key].add(node["id"])
    candidates_by_group = {
        (source, label): source_candidates(spine, links, graph[source], graph, label) if label else None
        for source, label in groups
    }
    claims = Counter(link for candidates in candidates_by_group.values() for link in (candidates or ()))
    results = []
    ambiguous_or_unavailable = 0
    for group, rows in groups.items():
        candidates = candidates_by_group[group]
        if candidates is None or any(claims[link] > 1 for link in candidates):
            ambiguous_or_unavailable += len(rows)
            results.extend({} for _ in rows)
            continue
        pool = list(candidates)
        pending = []
        for row in rows:
            verdicts = [
                target_matches(spine, spine.target(_href(spine.path[link], link)),
                               keys[row["target"]], known, row["target"], row["kind"])
                for link in pool
            ]
            if True in verdicts:
                pool.pop(verdicts.index(True))
                results.append(dict.fromkeys(CALL_AXES, True))
            else:
                pending.append(row)
        for row in pending:
            if not pool:
                results.append({"source_and_label": False})
                continue
            verdicts = [target_matches(spine, spine.target(_href(spine.path[link], link)),
                                       keys[row["target"]], known, row["target"], row["kind"])
                        for link in pool]
            index = verdicts.index(None) if None in verdicts else 0
            link = pool.pop(index)
            results.append({"source_and_label": True,
                            "link_integrity": spine.target(_href(spine.path[link], link)) is not None,
                            "target_semantics": verdicts[index]})
    return {
        **tally(results, CALL_AXES),
        "diagnostics": {
            "source_anchor_ambiguous_or_unavailable": ambiguous_or_unavailable,
            "source_and_label_not_matched": sum(row.get("source_and_label") is False
                                                for row in results),
            "intact_link_with_unresolved_target_identity": sum(
                row.get("link_integrity") is True and row.get("target_semantics") is None
                for row in results
            ),
        },
    }


def visual_reviews(doc, tool, pdf, epub, root, published):
    pins = published.get("documents", {}).get(doc, {}).get(tool)
    if not pins or pins["epub_sha256"] != _sha256(epub) or pins["pdf_sha256"] != _sha256(pdf):
        return {}, None
    evidence = root / "packs" / doc / "evidence.json"
    review = root / "objects" / tool / f"{doc}.json"
    require(_sha256(review) == pins["review_sha256"] and _sha256(evidence) == pins["evidence_sha256"],
            f"{doc}/{tool} visual review provenance")
    score = score_object_fidelity(pdf, evidence, epub, review)
    require(all(score[key] == pins[key] for key in ("review_sha256", "evidence_sha256", "categories")),
            f"{doc}/{tool} published object evidence")
    data, _ = _read_json(evidence)
    obligations = data["visual_obligations"]
    rows, _, _ = _reviews(review, {key: score[key] for key in (
        "pdf_sha256", "evidence_sha256", "epub_sha256")}, [_category(item) for item in obligations])
    mapped = defaultdict(list)
    for position, item in enumerate(obligations):
        if item.get("id") and position in rows:
            mapped[_category(item), item["id"], item.get("page")].append(rows[position])
    return mapped, {key: score[key] for key in ("review_sha256", "evidence_sha256", "reviewer_type")}


def math_reviews(args, pdf_hash, epubs):
    published, _ = _read_json(args.five_math)
    if pdf_hash != published["sha256"]["reference_pdf"] or not epubs:
        return {}
    pins = published["sha256"]
    require(_sha256(args.jats) == pins["jats"], "JATS provenance")
    editions = {}
    pair = {"baseline": "calibre", "candidate": "vermicell"}
    if all(tool in epubs and _sha256(epubs[tool]) == pins["epubs"][side]
           for side, tool in pair.items()):
        require(_sha256(args.math_reviews) == pins["final_math_reviews"], "math review provenance")
        scored = compare(args.jats, epubs["calibre"], epubs["vermicell"],
                         reviews=args.math_reviews, objective=True)
        for side, tool in pair.items():
            editions[tool] = (scored, side)
    for tool, epub in epubs.items():
        if tool not in editions:
            editions[tool] = (compare(args.jats, epub, epub, objective=True), "baseline")
    result = {}
    for tool, (scored, side) in editions.items():
        mapped = defaultdict(list)
        for row in scored["formulas"]:
            assessment = row[side]
            axes = dict(assessment["axes"])
            if "review" not in assessment or "visual" not in assessment["review"]["axes"]:
                axes["visual"] = None
            representation = assessment["representation"]
            if representation not in {"unresolved", "empty_gap", "mixed"}:
                axes["native_math"] = representation == "native_math"
            mapped[row["role"], row["id"]].append(axes)
        result[tool] = (mapped, {
            "jats_sha256": scored["jats_sha256"],
            "review_sha256": (pins["final_math_reviews"]
                              if any("review" in row[side] for row in scored["formulas"]) else None),
        })
    return result


def scoped_rows(category, overlay, graph, visual, math):
    candidate_rows = []
    by_id = {node["id"]: node for node in graph["nodes"]}
    for key in overlay["categories"][category]["nodes"]:
        node = by_id[key]
        if node["kind"] not in REQUIRED_KINDS[category]:
            continue
        if category == "math":
            role = {"inline-math": "inline-formula", "display-math": "disp-formula"}[node["kind"]]
            matches = [row for identifier in {key, *node.get("source_ids", [])}
                       for row in math.get((role, identifier), [])]
        else:
            matches = [row for identifier in {key, *node.get("source_ids", [])}
                       for row in visual.get((category[:-1], identifier, node["page"]), [])]
        candidate_rows.append(matches)
    claims = Counter(id(row) for matches in candidate_rows for row in matches)
    return [matches[0] if len(matches) == 1 and claims[id(matches[0])] == 1 else {}
            for matches in candidate_rows]


def run(args):
    require(_sha256(args.root / "freeze.json") == args.freeze_sha256, "layer freeze digest")
    frozen = verify_frozen(args.root, args.semantic_root, args.pdf_root, args.packs_root)
    matrix, matrix_hash = _read_json(args.matrix)
    published, object_hash = _read_json(args.five_objects)
    rows = {row["id"]: row for row in matrix["documents"]}
    results = {}
    for doc, pins in sorted(frozen["documents"].items()):
        require(rows[doc]["source_sha256"]["pdf"] == pins["pdf_sha256"], f"{doc} matrix source digest")
        graph, graph_hash = _read_json(args.semantic_root / "final" / f"{doc}.json")
        overlay, overlay_hash = _read_json(args.root / "final" / f"{doc}.json")
        require(graph_hash == pins["graph_sha256"] and overlay_hash == pins["final_sha256"],
                f"{doc} frozen input digest")
        pdf = args.pdf_root / f"{doc}.pdf"
        epubs = {}
        tools = {}
        for tool in TOOLS:
            artifact = rows[doc]["tools"][tool]["artifact"]
            tools[tool] = {"artifact": artifact, "verified": {}, "provisional": {}}
            if artifact["status"] == "returned":
                epub = args.output_root / tool / f"{doc}.epub"
                require(_sha256(epub) == artifact["epub_sha256"], f"{doc}/{tool} matrix EPUB digest")
                epubs[tool] = epub
        math = math_reviews(args, pins["pdf_sha256"], epubs)
        for tool, epub in epubs.items():
            visual, evidence = visual_reviews(doc, tool, pdf, epub, args.object_root, published)
            tools[tool]["visual_evidence"] = evidence
            math_rows, math_evidence = math.get(tool, ({}, None))
            tools[tool]["math_evidence"] = math_evidence
            for category in CATEGORIES:
                state = overlay["categories"][category]["status"]
                if state == "not_applicable":
                    continue
                bucket = ("verified" if state == "verified" and category not in pins["blocked_categories"]
                          and not any(pins["semantic_deferred"].values()) else "provisional")
                if category == "crossrefs":
                    score = score_callouts(epub, graph, overlay["relations"])
                else:
                    axes = MATH_AXES if category == "math" else DIMENSIONS[category[:-1]]
                    score = tally(scoped_rows(category, overlay, graph, visual, math_rows), axes)
                tools[tool][bucket][category] = score
        results[doc] = {"tools": tools, "pdf_sha256": pins["pdf_sha256"],
                        "graph_sha256": graph_hash, "overlay_sha256": overlay_hash,
                        "blocked_categories": pins["blocked_categories"],
                        "semantic_deferred": {key: len(value) if isinstance(value, list) else value
                                              for key, value in pins["semantic_deferred"].items()},
                        "category_status": {key: overlay["categories"][key]["status"] for key in CATEGORIES}}
    return {"version": 1, "freeze_sha256": args.freeze_sha256, "matrix_sha256": matrix_hash,
            "published_object_sha256": object_hash, "published_math_sha256": _sha256(args.five_math),
            "documents": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    paths = {
        "root": "work/layers5", "semantic-root": "work/semantic5",
        "pdf-root": "work/review-02/candidates/pdfs", "packs-root": "work/pilot50/packs",
        "matrix": "docs/matrix50.json", "output-root": "work/pilot50",
        "object-root": "work/pilot25", "five-objects": "docs/five-objects.json",
        "five-math": "docs/five-math.json", "math-reviews": "work/first5/math-reviews.json",
        "jats": "work/source-01/xml/plos-one-0337884.xml",
    }
    for flag, default in paths.items():
        parser.add_argument(f"--{flag}", type=Path, default=Path(default))
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    result = run(args)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, sort_keys=True, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
