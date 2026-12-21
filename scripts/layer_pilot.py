"""Integrate the frozen five-document layer pilot without publishing source text."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from reflowbench.layer_reference import read, require, verify_frozen

LAYER_PIN = "7004d1575fe53b4a000b98809c7c3d3f5a4fab24b83adce8d5c5e0aaf0f220ca"
MATRIX_PIN = "6f6a6461a12ac57c17996e38e7d1fc3312fc9d7da87669af43a40bd69103460e"
TOOLS = ("calibre", "pymupdf", "vermicell")
COMPONENT_PINS = {
    "semantic5": "b418c3c94f6a930ef878015430bbeeb4584f2f7a6f1e26554627b7575e2a0814",
    "layer-objects5": "2e46fb5e54947dbc7001041af7f95b7a53e34bf3333245268289a69c11011b01",
    "render5": "9a3f61783dbce0bc0502c41290b64d55c357e57b7e57fc91999f2d7cdf67d6f9",
    "layer-content5": "08bba3f407c275e6bf441b548e0b05b42f83abe893abbd1afe1a48777ea7f5f3",
}


def pinned(path, expected):
    data, digest = read(path)
    require(digest == expected, f"{path.name} SHA-256 differs")
    return data


def rows(data):
    documents = data["documents"]
    if isinstance(documents, dict):
        return documents
    indexed = {row["id"]: row for row in documents}
    require(len(indexed) == len(documents), "duplicate document IDs")
    return indexed


def check_component(name, data, expected_freeze, matrix, documents):
    require(data["freeze_sha256"] == expected_freeze, f"{name} reference pin")
    require(data["matrix_sha256"] == MATRIX_PIN, f"{name} matrix pin")
    indexed = rows(data)
    require(indexed.keys() == documents.keys(), f"{name} cohort IDs")
    for doc, entry in indexed.items():
        require(entry["tools"].keys() == set(TOOLS), f"{name}/{doc} tool IDs")
        for tool in TOOLS:
            require(entry["tools"][tool]["artifact"] == matrix[doc]["tools"][tool]["artifact"],
                    f"{name}/{doc}/{tool} matrix artifact")
    return indexed


def review(root, doc, pins):
    final = pinned(root / "final" / f"{doc}.json", pins["final_sha256"])
    decisions = pinned(root / "decisions" / f"{doc}.json", pins["decisions_sha256"])
    categories = {}
    for category, row in final["categories"].items():
        categories[category] = {
            **pins["discovery"][category],
            "final_status": row["status"],
            "effective_status": "blocked" if category in pins["blocked_categories"] else row["status"],
            "decision": decisions["categories"][category].get("status", "confirmed"),
        }
    items = {key: row["status"] for key, row in decisions["items"].items()}
    matched_nodes = {
        node for item in decisions["items"].values()
        if item["status"] == "accepted" for node in item["nodes"]
    }
    return {
        "reviewed_pages": [row["page"] for row in final["pages"]],
        "policies": dict(Counter(row["severity"] for row in final["policies"].values())),
        "inventoried_nodes": len(final["policies"]),
        "distinct_independently_mapped_nodes": len(matched_nodes),
        "discrepancies": [{key: row[key] for key in ("id", "page", "node", "layer")}
                          for row in final["discrepancies"]],
        "relations": [{key: row[key] for key in ("id", "kind", "source", "target")}
                      for row in final["relations"]],
        "blind_items": items,
        "blind_dispositions": dict(Counter(items.values())),
        "author_blind_status_disagreements": [
            cat for cat, row in categories.items() if row["author_status"] != row["blind_status"]
        ],
        "changed_fields": sorted(decisions["changes"]),
        "categories": categories,
    }


def build(root):
    docs = root / "docs"
    layer_root = root / "work/layers5"
    semantic_root = root / "work/semantic5"
    pinned(layer_root / "freeze.json", LAYER_PIN)
    frozen = verify_frozen(layer_root, semantic_root, root / "work/review-02/candidates/pdfs",
                           root / "work/pilot50/packs")
    semantic, semantic_hash = read(semantic_root / "freeze.json")
    matrix = rows(pinned(docs / "matrix50.json", MATRIX_PIN))
    pins = frozen["documents"]
    components = {}
    for name, pin in COMPONENT_PINS.items():
        data = pinned(docs / f"{name}.json", pin)
        freeze_hash = semantic_hash if name == "semantic5" else LAYER_PIN
        components[name] = check_component(name, data, freeze_hash, matrix, pins)
        if name == "render5":
            require(data["ids_sha256"] == sha256((layer_root / "ids").read_bytes()).hexdigest(), "render cohort pin")
    documents = {}
    for doc, ref in pins.items():
        require(matrix[doc]["source_sha256"]["pdf"] == ref["pdf_sha256"], f"{doc} matrix source pin")
        graph = semantic["documents"][doc]
        require(components["semantic5"][doc]["reference"] == graph
                and graph["final_sha256"] == ref["graph_sha256"], f"{doc} semantic graph pin")
        for name in ("layer-objects5", "layer-content5"):
            row = components[name][doc]
            for field, expected in (("pdf_sha256", ref["pdf_sha256"]),
                                    ("graph_sha256", ref["graph_sha256"]),
                                    ("overlay_sha256", ref["final_sha256"]),
                                    ("semantic_deferred", ref["semantic_deferred"])):
                require(row[field] == expected, f"{name}/{doc} {field}")
        info = review(layer_root, doc, ref)
        object_row = components["layer-objects5"][doc]
        require(object_row["blocked_categories"] == ref["blocked_categories"], f"{doc} object blocks")
        for category, status in object_row["category_status"].items():
            require(status == info["categories"][category]["final_status"], f"{doc}/{category} status")
        for tool in TOOLS:
            checked = object_row["tools"][tool]["verified"]
            require(not (set(checked) & set(ref["blocked_categories"]))
                    and (not checked or not any(ref["semantic_deferred"].values())),
                    f"{doc}/{tool} blocked object score")
            content = components["layer-content5"][doc]
            require(set(content["blocked_categories"]) <= set(ref["blocked_categories"]),
                    f"{doc} content blocks")
            require(not content["tools"][tool]["verified"] or
                    not (content["blocked_categories"] or any(ref["semantic_deferred"].values())),
                    f"{doc}/{tool} blocked content score")
        documents[doc] = {
            **info,
            **{key: value for key, value in ref.items() if key != "discovery"},
            "scores": {name: components[name][doc]["tools"] for name in COMPONENT_PINS},
        }
    return {"version": 1, "official": False, "freeze_sha256": LAYER_PIN,
            "semantic_freeze_sha256": semantic_hash, "matrix_sha256": MATRIX_PIN,
            "component_sha256": COMPONENT_PINS, "documents": documents}


def ratio(row):
    return f"{row['matched']}/{row['expected']}" if row["expected"] else "—"


def markdown(report):
    lines = [
        "# Five-document layer pilot",
        "",
        "The [integrated JSON](layers5.json) binds scores and artifact statuses to the frozen",
        "[six-layer reference](layer-reference.md) and the [50-document matrix](matrix50.json).",
        "This local pilot compares specific obligations and observations. It gives no ranking.",
        "",
        "| Document ID | Pages | Node policies | Independently mapped nodes | Source discrepancies | Relations | Blind accept / reject / defer | Blocked layer categories |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for doc, row in report["documents"].items():
        items = " / ".join(str(row["blind_dispositions"].get(k, 0)) for k in ("accepted", "rejected", "deferred"))
        blocked = ", ".join(row["blocked_categories"]) or "—"
        lines.append(f"| {doc} | {row['pages']} | {row['inventoried_nodes']} | "
                     f"{row['distinct_independently_mapped_nodes']} | {len(row['discrepancies'])} | "
                     f"{len(row['relations'])} | {items} | {blocked} |")
    lines += [
        "",
        "The policy count inventories frozen graph nodes. Mapped nodes are distinct nodes cited",
        "by accepted blind items after adjudication. An item can map to several nodes, several",
        "items can map to one node, and page coverage does not establish independent checking of",
        "every element. Disagreements below compare category statuses. They do not capture every",
        "difference in the reviewers’ inventories.",
        "",
        "PLOS also inherits four semantic uncertainties. Its semantic scores and object diagnostics",
        "remain exploratory or provisional. HAL’s metadata, Queensland’s figures and accessibility,",
        "and PLOS’s math and accessibility are blocked in the layer reference.",
        "",
        "## Category completeness",
        "",
        "V means verified, A means reviewed as inapplicable, and B means blocked. The JSON",
        "retains the author, blind and final statuses, dispositions and policy severity counts.",
        "",
    ]
    for doc, row in report["documents"].items():
        lines += [f"### {doc}", ""]
        for status, label in (("verified", "V"), ("not_applicable", "A"), ("blocked", "B")):
            cats = ", ".join(cat for cat, c in row["categories"].items() if c["effective_status"] == status)
            if cats:
                lines.append(f"- {label} — {cats}")
        disagreements = ", ".join(row["author_blind_status_disagreements"]) or "none"
        lines += [f"- Author–blind status disagreements — {disagreements}", ""]
    lines += [
        "## Tool comparisons",
        "",
        "Each row uses one returned artifact from the shared matrix. Policy counts give matched",
        "strict and licensed text occurrences over expected occurrences. Semantic columns give",
        "selectable note text, complete notes, heading labels, and main-order matches over",
        "eligible pairs. Links use the object check for link integrity and target semantics.",
        "Object cells give verified figure coverage and table cell content, then link integrity",
        "and target semantics. Browser cells give clipped text runs and overflowing chapters",
        "at 360 CSS px and 2× font scale. A dash denotes an unavailable or inapplicable result.",
        "The component JSON retains denominators, surplus and excluded candidates, provisional",
        "results, and observations at both widths and font scales.",
        "",
        "| Document ID | Tool | Status | Policy strict / licensed | Notes text / complete | Headings / order | Figures / tables / link integrity / target | Browser clipped runs / overflowing chapters |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for doc, row in report["documents"].items():
        scores = row["scores"]
        for tool in TOOLS:
            semantic = scores["semantic5"][tool]
            rendered = scores["render5"][tool]
            objects = scores["layer-objects5"][tool]["verified"]
            policy = scores["layer-content5"][tool]
            status = semantic["artifact"]["status"]
            if status != "returned":
                lines.append(f"| {doc} | {tool} | {status} | — | — | — | — | — |")
                continue
            policy_scores = []
            for mode in ("strict", "licensed"):
                result = policy["verified"].get(mode, {}).get("by_severity", {})
                totals = {key: sum(r[key] for r in result.values()) for key in ("expected", "matched")}
                policy_scores.append(ratio(totals))
            metrics = semantic.get("metrics") or semantic["exploratory_metrics"]
            notes = " · ".join(ratio(metrics["notes"][key]) for key in ("selectable_text", "complete"))
            order = metrics["main_order"]
            structure = " · ".join((ratio(metrics["headings"]["labels"]),
                                    ratio({"expected": order["eligible"], "matched": order["matched"]})))
            checks = []
            for category, dimension in (("figures", "coverage"), ("tables", "cell_content"),
                                        ("crossrefs", "link_integrity"), ("crossrefs", "target_semantics")):
                result = objects.get(category, {}).get("dimensions", {}).get(dimension, {})
                checks.append(ratio({"matched": result.get("pass"), "expected": result.get("denominator")}))
            narrow = next((obs["counts"] for obs in rendered["observations"]
                           if obs["width_css_px"] == 360 and obs["font_scale"] == 2), None)
            browser = "—"
            if narrow is not None:
                browser = f"{narrow['text_runs_clipped']} · {narrow['viewport_overflow_chapters']}"
            lines.append(f"| {doc} | {tool} | {semantic['score_status']} | "
                         f"{' · '.join(policy_scores)} | {notes} | {structure} | "
                         f"{' · '.join(checks)} | {browser} |")
    common = [
        row for row in report["documents"].values()
        if all(row["scores"]["layer-content5"][tool]["verified"] for tool in TOOLS)
    ]
    lines += [
        "",
        "In the Wikimedia guide, Vermicell had 7 internally consistent typed round trips for",
        "8 reference notes and matched 0/8 exact note bodies. Calibre and PyMuPDF retained 8/8",
        "selectable note texts but had no typed round trips. The separate 1/1 link-integrity",
        "result on Vermicell covers an assessed cross-reference link.",
        "",
        "On the common verified text set (Wikimedia, HAL and Queensland), the scores count",
        "whole-passage occurrence matches. Character accuracy has a different denominator.",
        "PLOS contributes provisional results and Vermicell refused the Storybooks Canada PDF.",
        "",
        "| Tool | Strict occurrences | Licensed occurrences |",
        "| --- | ---: | ---: |",
    ]
    for tool in TOOLS:
        scores = []
        for mode in ("strict", "licensed"):
            records = [
                record for row in common
                for record in row["scores"]["layer-content5"][tool]["verified"][mode]["by_severity"].values()
            ]
            scores.append(ratio({key: sum(record[key] for record in records)
                                 for key in ("matched", "expected")}))
        lines.append(f"| {tool} | {scores[0]} | {scores[1]} |")
    lines += [
        "",
        "PLOS provisional math coverage counts passes over assessed formulas. The assessed",
        "subsets differ by tool. The unassessed counts show coverage of the 241-formula inventory.",
        "",
        "| Tool | Provisional PLOS math coverage | Unassessed |",
        "| --- | ---: | ---: |",
    ]
    for tool in TOOLS:
        result = report["documents"]["plos-one-0337884"]["scores"]["layer-objects5"][tool]
        math = result["provisional"]["math"]["dimensions"]["coverage"]
        lines.append(f"| {tool} | {math['pass']}/{math['denominator']} | {math['unassessed']} |")
    lines += [
        "",
        "The provisional PLOS visual math review recorded 20 passes, 5 failures and 216",
        "unassessed formulas for Vermicell, and 2 passes, 23 failures and 216 unassessed for",
        "Calibre. PyMuPDF has no visual math judgments. The results describe the assessed",
        "formulas only.",
        "",
        "Calibre and Vermicell supply native EPUBs. PyMuPDF extraction feeds the shared writer,",
        "whose markup and omissions affect the structure, object and browser results.",
        "Reference preparation used PyMuPDF text and geometry as evidence. Shared extraction",
        "behavior may favor PyMuPDF on matching and ordering or carry the same omissions into",
        "both sides. Visible-PDF review, publisher evidence and adjudication address specific",
        "disagreements, while parser dependence remains a limit on the comparison.",
        "",
        "The browser probe measures Chromium DOM, layout and accessibility-tree observations.",
        "EPUB reader pagination, assistive-technology behavior and full visual fidelity remain",
        "outside that probe. See the [browser method](render-probe.md), [semantic method](semantic-pilot.md),",
        "and [object method](layer-objects.md) for denominators and limitations.",
        "",
        "The [editorial controls](editorial-controls.md) distinguish a valid EPUB from a damaged",
        "EPUB that preserves hidden or repeated material and loses visible content. Their editorial",
        "edit counts are 0 and 120 even as the raw-text edit count improves from 127 to 24. The",
        "[browser controls](../tests/test_render_probe.py) contrast flowing, named content with",
        "clipping, broken images, unnamed controls and heading gaps. These synthetic checks",
        "exercise the scoring and observation paths separately from the five-document comparison.",
        "",
        "Regenerate both reports from the repository root.",
        "",
        "```sh",
        "python -m scripts.layer_pilot",
        "```",
    ]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=Path("."), type=Path)
    args = parser.parse_args()
    report = build(args.root)
    prose = markdown(report)
    docs = args.root / "docs"
    (docs / "layers5.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (docs / "layers5.md").write_text(prose, encoding="utf-8")


if __name__ == "__main__":
    main()
