"""Validate, seal, and freeze six-layer reviews of frozen semantic references."""

import argparse
from pathlib import Path

from . import semantic_reference as semantic
from .semantic_reference import (
    ReferenceError, array, index, integer, nonblank, read, require, write_manifest,
)

LAYERS = frozenset("source content structure editorial presentation verification".split())
CATEGORIES = frozenset("""
    text order repetition visibility math tables figures crossrefs typography lists
    navigation notes headings language accessibility metadata reflow special
""".split())
STATUSES = ("verified", "not_applicable", "unresolved", "not_reviewed")
INCOMPLETE = ("unresolved", "not_reviewed")
TRANSFORMS = frozenset("""
    identity unicode-normalization soft-hyphen-removal line-wrap-adjustment
    whitespace-normalization reflow none
""".split())
REPRESENTATIONS = frozenset("""
    text image math table link list heading metadata excluded figure note formula
    caption svg mathml accessible-text html
""".split())
REQUIRED_KINDS = {
    "math": {"inline-math", "display-math"},
    "tables": {"table"},
    "figures": {"figure"},
    "lists": {"list-item", "fact-list", "list"},
    "notes": {"note", "noteref", "footnote", "endnote"},
    "headings": {"title", "heading", "subtitle"},
}


CALLOUT_TARGET_KINDS = {
    "bibliography-callout": {"bibliography-entry"},
    "equation-callout": {"display-math", "inline-math"},
    "figure-callout": {"figure"},
    "metadata-callout": {"metadata", "affiliation"},
    "note-callout": {"note", "footnote", "endnote"},
    "section-callout": {"heading", "title", "subtitle", "section"},
    "table-callout": {"table"},
}


def object_keys(value, keys, field):
    require(isinstance(value, dict) and value.keys() == set(keys), field)
    return value


def page_in_range(page, pages):
    return integer(page) and 1 <= page <= pages


def strings(value, field, *, allowed=None, unique=False):
    value = array(value, field)
    require(all(nonblank(s) and (allowed is None or s in allowed) for s in value), field)
    if unique:
        require(len(set(value)) == len(value), field)
    return value


def validate_identity(report, doc, field):
    require(isinstance(report, dict) and integer(report.get("version"))
            and report["version"] == 1 and report.get("id") == doc, field)


def node_refs(value, nodes, field):
    return strings(value, field, allowed=nodes, unique=True)


def blind_category(item):
    return item.get("category", item["kind"] if item["kind"] in CATEGORIES else None)


def validate_report(report, doc, pins, nodes, *, blind=False):
    validate_identity(report, doc, "report identity")
    require(report.get("pdf_sha256") == pins["pdf_sha256"], "report PDF digest")
    pages = pins["pages"]
    observed = set()
    for row in array(report.get("pages"), "page observations"):
        require(isinstance(row, dict) and page_in_range(row.get("page"), pages)
                and row["page"] not in observed, "observation page")
        require(strings(row.get("observations"), "page observations"), "page observations")
        observed.add(row["page"])
    require(observed == set(range(1, pages + 1)), "observation page coverage")

    categories = object_keys(report.get("categories"), CATEGORIES, "category coverage")
    for category, row in categories.items():
        field = f"{category} coverage"
        require(isinstance(row, dict) and row.get("status") in STATUSES
                and nonblank(row.get("basis")), field)
        if not blind:
            refs = node_refs(row.get("nodes"), nodes, field)
            typed_nodes = {n for n, node in nodes.items()
                           if node["kind"] in REQUIRED_KINDS.get(category, ())}
            if row["status"] == "verified":
                require(refs and typed_nodes <= set(refs), field)
            if row["status"] == "not_applicable":
                require(not refs and not typed_nodes, field)

    if blind:
        require(not ({"graph_sha256", "policies", "discrepancies", "relations"} & report.keys()),
                "blind report contains graph evidence")
        items = index(report.get("items"), "blind items")
        for item in items.values():
            require(page_in_range(item.get("page"), pages) and nonblank(item.get("kind"))
                    and nonblank(item.get("label")), "blind item")
            if "category" in item:
                require(isinstance(item["category"], str) and item["category"] in CATEGORIES,
                        "blind item category")
        attributed = {blind_category(item) for item in items.values()}
        for category, row in categories.items():
            require(row["status"] != "not_applicable" or category not in attributed,
                    "blind negative category contradicts inventory")
            require(row["status"] != "verified" or category in attributed or None in attributed,
                    "blind verified category evidence")
        return items

    require(report.get("graph_sha256") == pins["graph_sha256"], "report graph digest")
    policies = object_keys(report.get("policies"), nodes, "node policy coverage")
    for node_id, policy in policies.items():
        require(isinstance(policy, dict), "node policy")
        excluded = nodes[node_id]["kind"] == "exclude"
        count = policy.get("occurrences")
        require(integer(count) and (count == 0 if excluded else count > 0), "policy occurrences")
        require(policy.get("severity") in ("minor", "major", "critical"), "policy severity")
        transforms = strings(policy.get("transforms"), "policy transforms",
                             allowed=TRANSFORMS, unique=True)
        reps = strings(policy.get("representations"), "policy representations",
                       allowed=REPRESENTATIONS, unique=True)
        require("none" not in transforms or len(transforms) == 1, "policy transforms")
        require(all(rep == "excluded" for rep in reps) if excluded
                else reps and "excluded" not in reps, "policy representations")
        strings(policy.get("constraints"), "policy constraints")
    for row in index(report.get("discrepancies"), "discrepancies").values():
        require(nonblank(row.get("node")) and row["node"] in nodes
                and page_in_range(row.get("page"), pages)
                and nodes[row["node"]]["page"] == row["page"], "discrepancy anchor")
        require(nonblank(row.get("layer")) and row["layer"] in LAYERS
                and all(nonblank(row.get(k)) for k in ("visible", "observed", "canonical", "reason")),
                "discrepancy evidence")
    for row in index(report.get("relations"), "relations").values():
        kind = row.get("kind")
        require(nonblank(kind), "relation kind")
        source, target = node_refs([row.get("source"), row.get("target")], nodes,
                                   "relation endpoints")
        if kind.endswith("-callout"):
            require(nonblank(row.get("label")), "callout label")
            require(nodes[source]["kind"] != "exclude", "callout source kind")
            require(kind in CALLOUT_TARGET_KINDS
                    and nodes[target]["kind"] in CALLOUT_TARGET_KINDS[kind], "callout target kind")
            require(categories["crossrefs"]["status"] != "not_applicable", "callout crossrefs coverage")
    return None


def collect_seal(root, semantic_root, pdf_root, packs_root, roles):
    object_keys(roles, ("author", "blind"), "reviewer roles")
    require(all(nonblank(name) and name == name.strip() for name in roles.values())
            and roles["author"].casefold() != roles["blind"].casefold(), "distinct reviewers")
    base = semantic.verify_frozen(semantic_root, pdf_root, packs_root)
    stored_base, base_hash = read(semantic_root / "freeze.json")
    require(base == stored_base, "semantic freeze changed")
    documents = {}
    artifacts = {}
    cohort = semantic.load_cohort(root)
    require(set(cohort) == base["documents"].keys(), "semantic cohort coverage")
    for doc in cohort:
        pins = base["documents"][doc]
        graph, graph_hash = read(semantic_root / "final" / f"{doc}.json")
        require(graph_hash == pins["final_sha256"], "semantic graph changed")
        nodes = index(graph["nodes"], "semantic nodes")
        report_pins = {"pdf_sha256": pins["pdf_sha256"], "pages": pins["pages"],
                       "graph_sha256": graph_hash}
        author, author_hash = read(root / "author" / f"{doc}.json")
        blind, blind_hash = read(root / "blind" / f"{doc}.json")
        validate_report(author, doc, report_pins, nodes)
        items = validate_report(blind, doc, report_pins, nodes, blind=True)
        documents[doc] = {**report_pins, "author_sha256": author_hash, "blind_sha256": blind_hash}
        artifacts[doc] = (author, blind, items, nodes, pins["deferred"])
    return {"version": 1, "roles": roles, "semantic_freeze_sha256": base_hash,
            "documents": documents}, artifacts


def adjudicate(decisions, doc, roles, seal_hash, final_hash, author, blind, final, items, nodes):
    validate_identity(decisions, doc, "adjudication identity")
    adjudicator = decisions.get("adjudicator")
    require(nonblank(adjudicator)
            and adjudicator.strip().casefold() not in {v.casefold() for v in roles.values()},
            "distinct adjudicator")
    require(decisions.get("seal_sha256") == seal_hash
            and decisions.get("final_sha256") == final_hash, "adjudication pins")

    item_rows = object_keys(decisions.get("items"), items, "blind disposition coverage")
    reviewed = {category: set() for category in CATEGORIES}
    accepted = {category: set() for category in CATEGORIES}
    blocked = set()
    for item_id, row in item_rows.items():
        require(isinstance(row, dict) and nonblank(row.get("reason"))
                and row.get("status") in ("accepted", "rejected", "deferred"),
                "blind disposition")
        item = items[item_id]
        inferred = blind_category(item)
        category = row.get("category", inferred)
        require(nonblank(category) and category in CATEGORIES
                and (inferred is None or category == inferred), "blind disposition category")
        reviewed[category].add(item_id)
        if row["status"] == "accepted":
            refs = node_refs(row.get("nodes"), nodes, "accepted item nodes")
            require(refs and all(nodes[n]["page"] == item["page"] for n in refs),
                    "accepted item page binding")
            require(set(refs) <= set(final["categories"][category]["nodes"]),
                    "accepted item category binding")
            accepted[category].update(refs)
        else:
            require("nodes" not in row, "unaccepted item nodes")
            if row["status"] == "deferred":
                blocked.add(category)

    category_rows = object_keys(decisions.get("categories"), CATEGORIES, "category decisions")
    agreement = {}
    for category, row in category_rows.items():
        require(isinstance(row, dict) and nonblank(row.get("reason"))
                and row.get("status", "confirmed") in ("confirmed", "resolved", "deferred"),
                "category decision")
        author_status = author["categories"][category]["status"]
        blind_status = blind["categories"][category]["status"]
        final_status = final["categories"][category]["status"]
        require(blind_status != "verified" or reviewed[category], "blind verified category evidence")
        require(blind_status != "not_applicable" or not reviewed[category],
                "blind negative category contradicts inventory")
        if final_status in INCOMPLETE or row.get("status") == "deferred":
            blocked.add(category)
        if (author_status != blind_status or author_status in INCOMPLETE
                or final_status != author_status) and category not in blocked:
            require(row.get("status") == "resolved", "explicit category reconciliation")
        authored = set(author["categories"][category]["nodes"])
        agreement[category] = {
            "author_status": author_status, "blind_status": blind_status,
            "reviewer_items": len(reviewed[category]),
            "shared_nodes": len(authored & accepted[category]),
            "author_only_nodes": len(authored - accepted[category]),
            "blind_only_accepted_nodes": len(accepted[category] - authored),
        }

    changed = {k for k in author.keys() | final.keys()
               if k != "categories" and (k not in author or k not in final or author[k] != final[k])}
    changes = object_keys(decisions.get("changes"), changed, "final change coverage")
    require(all(isinstance(row, dict) and nonblank(row.get("reason")) for row in changes.values()),
            "final change reasons")
    return sorted(blocked), agreement


def build_freeze(root, semantic_root, pdf_root, packs_root):
    seal, seal_hash = read(root / "seal.json")
    require(isinstance(seal, dict), "seal manifest")
    current, artifacts = collect_seal(root, semantic_root, pdf_root, packs_root, seal.get("roles"))
    require(seal == current, "sealed inputs differ")
    documents = {}
    for doc, pins in seal["documents"].items():
        author, blind, items, nodes, semantic_deferred = artifacts[doc]
        final, final_hash = read(root / "final" / f"{doc}.json")
        validate_report(final, doc, pins, nodes)
        decisions, decisions_hash = read(root / "decisions" / f"{doc}.json")
        blocked, agreement = adjudicate(decisions, doc, seal["roles"], seal_hash, final_hash,
                                        author, blind, final, items, nodes)
        documents[doc] = {**pins, "final_sha256": final_hash, "decisions_sha256": decisions_hash,
                          "blocked_categories": blocked, "discovery": agreement,
                          "semantic_deferred": semantic_deferred,
                          "resolved": not blocked and not any(semantic_deferred.values())}
    return {"version": 1, "seal_sha256": seal_hash, "documents": documents}


def verify_frozen(root, semantic_root, pdf_root, packs_root):
    manifest, _ = read(root / "freeze.json")
    require(manifest == build_freeze(root, semantic_root, pdf_root, packs_root),
            "frozen inputs differ")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("seal", "freeze", "verify"))
    for name in ("root", "semantic-root", "pdf-root", "packs-root"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--author")
    parser.add_argument("--blind-reviewer")
    args = parser.parse_args(argv)
    paths = args.root, args.semantic_root, args.pdf_root, args.packs_root
    if args.stage == "seal" and (not args.author or not args.blind_reviewer):
        parser.error("seal requires --author and --blind-reviewer")
    if args.stage != "seal" and (args.author is not None or args.blind_reviewer is not None):
        parser.error("role arguments are only valid for seal")
    try:
        if args.stage == "seal":
            manifest, _ = collect_seal(*paths, {"author": args.author, "blind": args.blind_reviewer})
            write_manifest(args.root / "seal.json", manifest)
        elif args.stage == "freeze":
            manifest = build_freeze(*paths)
            write_manifest(args.root / "freeze.json", manifest)
        else:
            manifest = verify_frozen(*paths)
    except ReferenceError as error:
        parser.exit(1, f"layer reference gate failed ({error})\n")
    except FileExistsError:
        parser.exit(1, "layer reference gate failed (manifest already exists)\n")
    except FileNotFoundError:
        parser.exit(1, "layer reference gate failed (required artifact missing)\n")
    except (ValueError, OSError, RuntimeError, ImportError):
        parser.exit(1, "layer reference gate failed (unable to read or write artifacts)\n")
    pending = sum(not row.get("resolved", True) for row in manifest["documents"].values())
    print(f"{args.stage} completed for {len(manifest['documents'])} documents "
          f"({pending} with deferred scopes)")


if __name__ == "__main__":
    main()
