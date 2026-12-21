"""Validate and freeze independently reviewed semantic references."""

import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


class ReferenceError(ValueError):
    """A semantic reference gate failed."""


def require(condition, field):
    if not condition:
        raise ReferenceError(field)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def read(path):
    data = path.read_bytes()
    return json.loads(data, object_pairs_hook=unique_object), sha256(data).hexdigest()


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def integer(value):
    return type(value) is int


def array(value, field):
    require(isinstance(value, list), field)
    return value


def index(values, field):
    result = {}
    for row in array(values, field):
        require(isinstance(row, dict) and nonblank(row.get("id")), field)
        require(row["id"] not in result, field)
        result[row["id"]] = row
    return result


LANGUAGE_TAG = re.compile(
    r"(?:(?:[a-z]{2,3}(?:-[a-z]{3}){0,3}|[a-z]{4,8})"
    r"(?:-[a-z]{4})?(?:-[a-z]{2}|-[0-9]{3})?"
    r"(?:-[a-z0-9]{5,8}|-[0-9][a-z0-9]{3})*"
    r"(?:-[0-9a-wy-z](?:-[a-z0-9]{2,8})+)*(?:-x(?:-[a-z0-9]{1,8})+)?"
    r"|x(?:-[a-z0-9]{1,8})+)", re.ASCII,
)
GRANDFATHERED_TAGS = frozenset("""
    art-lojban cel-gaulish en-gb-oed i-ami i-bnn i-default i-enochian i-hak
    i-klingon i-lux i-mingo i-navajo i-pwn i-tao i-tay i-tsu no-bok no-nyn
    sgn-be-fr sgn-be-nl sgn-ch-de zh-guoyu zh-hakka zh-min zh-min-nan zh-xiang
""".split())


def language(value):
    # Check tag syntax without requiring the live registry.
    if not isinstance(value, str):
        return False
    tag = value.lower()
    if tag in GRANDFATHERED_TAGS:
        return True
    if not LANGUAGE_TAG.fullmatch(tag):
        return False
    subtags = tag.split("-")[1:]
    extensions = []
    for part in subtags:
        if part == "x":
            break
        if len(part) == 1:
            extensions.append(part)
    return len(extensions) == len(set(extensions))


def acyclic(edges, field):
    pending = {node: len(targets) for node, targets in edges.items()}
    incoming = {node: [] for node in edges}
    for node, targets in edges.items():
        for target in targets:
            incoming[target].append(node)
    ready = [node for node, count in pending.items() if not count]
    visited = 0
    while ready:
        visited += 1
        for previous in incoming[ready.pop()]:
            pending[previous] -= 1
            if pending[previous] == 0:
                ready.append(previous)
    require(visited == len(edges), field)


def validate_base(obj, doc, pdf):
    require(isinstance(obj, dict) and integer(obj.get("version"))
            and obj["version"] == 1 and obj.get("id") == doc, "reference identity")
    require(obj.get("pdf_sha256") == pdf, "PDF digest")
    uncertainty = array(obj.get("uncertainties"), "uncertainties")
    require(all(map(nonblank, uncertainty)), "uncertainties")


def validate_graph(graph, doc, pdf, reference, pages, plan):
    validate_base(graph, doc, pdf)
    require(graph.get("reference_sha256") == reference, "reference digest")
    require(integer(graph.get("pages")) and graph["pages"] == pages, "page count")
    require(language(graph.get("language")), "graph language")
    nodes = index(graph.get("nodes"), "nodes")
    used = set()
    headings = {}
    ordering = {node: set() for node in nodes}
    anchors = {node: [] for node in nodes}
    continuations = {node: [] for node in nodes}
    translations = {node: [] for node in nodes}

    def target(value, field, kind=None):
        require(isinstance(value, str) and value in nodes, field)
        node = nodes[value]
        require(kind is None or node["kind"] == kind, field)
        return node

    for node in nodes.values():
        kind = node.get("kind")
        require(nonblank(kind) and isinstance(node.get("text"), str), "node kind/text")
        page = node.get("page")
        require(integer(page) and 1 <= page <= pages, "node page")
        bbox = array(node.get("bbox"), "node bounding box")
        require(len(bbox) == 4
                and all(type(x) in (int, float) and 0 <= x <= 1 for x in bbox)
                and bbox[0] < bbox[2] and bbox[1] < bbox[3], "node bounding box")
        if "language" in node:
            require(language(node["language"]), "node language")
        for obj in (graph, node):
            if "direction" in obj:
                require(obj["direction"] in ("ltr", "rtl", "auto"), "direction")
        ids = array(node.get("source_ids"), "node source IDs")
        require(all(isinstance(item, str) and item in plan for item in ids)
                and len(set(ids)) == len(ids), "node source IDs")
        used.update(ids)

    for node_id, node in nodes.items():
        kind = node["kind"]
        if "anchor" in node:
            anchor = target(node["anchor"], "anchor")
            require(anchor is not node and anchor["kind"] != "exclude", "anchor")
            anchors[node_id].append(node["anchor"])
        if node.get("section") is not None:
            require(target(node["section"], "section", "heading") is not node, "section")
        if "continuation_of" in node:
            previous = target(node["continuation_of"], "continuation target")
            require(previous["kind"] != "exclude" and kind != "exclude", "continuation kind")
            require(isinstance(node.get("join_with"), str), "continuation join_with")
            continuations[node_id].append(node["continuation_of"])
        else:
            require("join_with" not in node, "continuation join_with")
        if node.get("translation_of") is not None:
            original = target(node["translation_of"], "translation target")
            require(original["kind"] == kind and kind != "exclude", "translation kind")
            require(node.get("language", graph["language"]).lower()
                    != original.get("language", graph["language"]).lower(),
                    "translation language")
            translations[node_id].append(node["translation_of"])
        if "captions" in node:
            captions = array(node["captions"], "captions")
            for caption in captions:
                require(target(caption, "caption", "caption") is not node, "caption")
        if kind == "exclude":
            require(nonblank(node.get("reason")), "exclusion reason")
        if kind == "heading":
            level = node.get("level")
            require(integer(level) and level > 0 and type(node.get("toc")) is bool
                    and "parent" in node, "heading metadata")
            parent = node["parent"]
            headings[node_id] = [] if parent is None else [parent]
            if parent is not None:
                parent_level = target(parent, "heading parent", "heading").get("level")
                require(integer(parent_level) and parent_level < level, "heading parent level")
        if kind == "note":
            marker = target(node.get("marker"), "note marker", "noteref")
            placements = array(node.get("placements"), "note placements")
            require(marker.get("target") == node_id and nonblank(node.get("label"))
                    and nonblank(node["text"]) and placements and all(p in ("inline", "after-paragraph",
                                                "section-end", "book-end")
                                           for p in placements), "note metadata")
        if kind == "noteref":
            require("anchor" in node and anchor["kind"] not in ("noteref", "note")
                    and nonblank(node["text"]), "noteref anchor/text")
            if "offset" in node:
                offset = node["offset"]
                require(integer(offset) and 0 <= offset <= len(anchor["text"]), "noteref offset")
            note = target(node.get("target"), "noteref target", "note")
            require(note.get("marker") == node_id, "note reciprocal binding")
    require(used == set(plan), "source plan coverage")
    for edge in array(graph.get("order"), "order"):
        require(isinstance(edge, list) and len(edge) == 2, "order edge")
        before, after = edge
        target(before, "order endpoint")
        target(after, "order endpoint")
        require(after not in ordering[before], "duplicate order edge")
        ordering[before].add(after)
    acyclic(ordering, "cyclic order")
    acyclic(headings, "cyclic heading hierarchy")
    acyclic(anchors, "cyclic anchors")
    acyclic(continuations, "cyclic continuations")
    acyclic(translations, "cyclic translations")
    return nodes


def validate_inventory(blind, doc, pdf, pages):
    validate_base(blind, doc, pdf)
    require(blind.get("reviewer") == "blind", "inventory role")
    seen = set()
    for row in array(blind.get("pages"), "inventory pages"):
        require(isinstance(row, dict), "inventory page")
        page = row.get("page")
        require(integer(page) and 1 <= page <= pages and page not in seen, "inventory page")
        seen.add(page)
        observations = array(row.get("observations"), "page observations")
        require(observations and all(map(nonblank, observations)), "page observations")
    require(len(seen) == pages, "inventory page coverage")
    items = index(blind.get("items"), "inventory items")
    for item in items.values():
        page = item.get("page")
        require(integer(page) and page in seen and nonblank(item.get("kind"))
                and nonblank(item.get("label")), "inventory item")
    return items


def dispositions(decisions, keys, statuses, field):
    require(isinstance(decisions, dict) and decisions.keys() == set(keys), field)
    for value in decisions.values():
        require(isinstance(value, dict) and value.get("status") in statuses
                and nonblank(value.get("reason")), field)
    return sum(value["status"] == "deferred" for value in decisions.values())


def adjudicate(decisions, doc, roles, seal_hash, final_hash,
               author, blind, final, authored, reviewed, nodes):
    require(isinstance(decisions, dict) and integer(decisions.get("version"))
            and decisions["version"] == 1 and decisions.get("id") == doc,
            "adjudication identity")
    adjudicator = decisions.get("adjudicator")
    require(nonblank(adjudicator)
            and adjudicator.strip().casefold() not in {r.casefold() for r in roles.values()},
            "distinct adjudicator")
    require(decisions.get("seal_sha256") == seal_hash
            and decisions.get("final_sha256") == final_hash, "adjudication digest")
    items = decisions.get("items")
    require(isinstance(items, dict) and items.keys() == reviewed.keys(),
            "reviewer item disposition coverage")
    mapped = set()
    deferred = 0
    for item_id, row in items.items():
        require(isinstance(row, dict), "reviewer item disposition")
        status = row.get("status")
        if status == "accepted":
            targets = array(row.get("nodes"), "reviewer item mapping")
            require(targets and all(isinstance(n, str) and n in nodes for n in targets)
                    and len(set(targets)) == len(targets), "reviewer item mapping")
            require(all(nodes[n]["kind"] != "exclude" for n in targets)
                    or reviewed[item_id]["kind"] in ("exclude", "furniture", "folio", "boilerplate")
                    or nonblank(row.get("reason")), "reviewer exclusion mapping")
            require(any(nodes[n]["page"] == reviewed[item_id]["page"] for n in targets),
                    "reviewer item page binding")
            mapped.update(targets)
        else:
            require(status in ("rejected", "deferred") and nonblank(row.get("reason"))
                    and "nodes" not in row, "reviewer item disposition")
            deferred += status == "deferred"

    deferred_nodes = dispositions(decisions.get("author_only"), nodes.keys() - mapped,
                                  ("confirmed", "deferred"), "unmapped final node coverage")
    uncertainties = {f"{role}:{i}" for role, artifact in
                     (("author", author), ("blind", blind), ("final", final))
                     for i in range(len(artifact["uncertainties"]))}
    deferred_uncertainties = dispositions(decisions.get("uncertainties"), uncertainties,
                                          ("resolved", "deferred"), "uncertainty coverage")
    changes = {f"node:{n}" for n in authored.keys() | nodes.keys()
               if authored.get(n) != nodes.get(n)}
    changes.update(k for k in author.keys() | final.keys()
                   if k != "nodes" and author.get(k) != final.get(k))
    recorded = decisions.get("changes")
    require(isinstance(recorded, dict) and recorded.keys() == changes
            and all(isinstance(row, dict) and nonblank(row.get("reason"))
                    for row in recorded.values()), "final change coverage")
    return {"reviewer_items": deferred, "final_nodes": deferred_nodes,
            "uncertainties": deferred_uncertainties}


def load_cohort(root):
    ids = root.joinpath("ids").read_text().split()
    require(ids and len(set(ids)) == len(ids)
            and all(re.fullmatch(r"[a-z0-9][a-z0-9-]*", doc) for doc in ids),
            "cohort IDs")
    return ids


def input_paths(pdf_root, packs_root, doc):
    pack = packs_root / doc
    return pdf_root / f"{doc}.pdf", pack / "reference.txt", pack / "plan.json"


def read_inputs(paths, doc):
    import pymupdf

    pdf_path, reference_path, plan_path = paths
    pdf = digest(pdf_path)
    reference = digest(reference_path)
    plan, plan_hash = read(plan_path)
    require(isinstance(plan, dict) and plan.get("pdf_sha256") == pdf
            and plan.get("source_sha256") == reference, "plan input pins")
    with pymupdf.open(pdf_path) as document:
        pages = document.page_count
    evidence_path = plan_path.with_name("evidence.json")
    evidence_hash = None
    if evidence_path.exists():
        evidence, evidence_hash = read(evidence_path)
        require(isinstance(evidence, dict) and evidence.get("id") == doc, "evidence identity")
        for section, key, expected in (
            ("source", "sha256", pdf),
            ("transcription", "reference_sha256", reference),
            ("editorial", "plan_sha256", plan_hash),
        ):
            row = evidence.get(section)
            require(isinstance(row, dict) and (key not in row or row[key] == expected), "evidence input pins")
    return pdf, reference, pages, index(plan.get("elements"), "plan elements"), plan_hash, evidence_hash


def collect_seal(root, pdf_root, packs_root, roles):
    require(isinstance(roles, dict) and roles.keys() == {"author", "blind"}
            and all(nonblank(value) and value == value.strip() for value in roles.values())
            and roles["author"].casefold() != roles["blind"].casefold(),
            "distinct author and blind reviewer identities")
    documents = {}
    artifacts = {}
    for doc in load_cohort(root):
        paths = input_paths(pdf_root, packs_root, doc)
        pdf, reference, pages, plan, plan_hash, evidence_hash = read_inputs(paths, doc)
        author, author_hash = read(root / "author" / f"{doc}.json")
        blind, blind_hash = read(root / "blind" / f"{doc}.json")
        authored = validate_graph(author, doc, pdf, reference, pages, plan)
        reviewed = validate_inventory(blind, doc, pdf, pages)
        documents[doc] = {"pdf_sha256": pdf, "reference_sha256": reference,
                          "plan_sha256": plan_hash, "evidence_sha256": evidence_hash, "pages": pages,
                          "author_sha256": author_hash, "blind_sha256": blind_hash}
        artifacts[doc] = author, blind, authored, reviewed, plan
    return {"version": 1, "roles": roles, "documents": documents}, artifacts


def build_freeze(root, pdf_root, packs_root):
    seal, seal_hash = read(root / "seal.json")
    require(isinstance(seal, dict), "seal manifest")
    current_seal, artifacts = collect_seal(root, pdf_root, packs_root, seal.get("roles"))
    require(seal == current_seal, "sealed inputs differ")
    results = {}
    for doc, pins in seal["documents"].items():
        author, blind, authored, reviewed, plan = artifacts[doc]
        final, final_hash = read(root / "final" / f"{doc}.json")
        nodes = validate_graph(final, doc, pins["pdf_sha256"], pins["reference_sha256"],
                               pins["pages"], plan)
        decisions, decisions_hash = read(root / "decisions" / f"{doc}.json")
        deferred = adjudicate(decisions, doc, seal["roles"], seal_hash, final_hash,
                              author, blind, final, authored, reviewed, nodes)
        results[doc] = {**pins, "final_sha256": final_hash, "decisions_sha256": decisions_hash,
                        "deferred": deferred, "resolved": not any(deferred.values())}
    return {"version": 1, "seal_sha256": seal_hash, "documents": results}


def verify_frozen(root, pdf_root, packs_root):
    """Verify all current inputs against the existing freeze manifest."""
    manifest, _ = read(root / "freeze.json")
    require(manifest == build_freeze(root, pdf_root, packs_root), "frozen inputs differ")
    return manifest


def write_manifest(path, manifest):
    # Exclusive create prevents replacing a prior checkpoint.
    payload = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent) as stream:
        stream.write(payload)
        stream.flush()
        path.hardlink_to(stream.name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("seal", "freeze", "verify"))
    for name in ("root", "pdf-root", "packs-root"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--author")
    parser.add_argument("--blind-reviewer")
    args = parser.parse_args(argv)
    inputs = args.root, args.pdf_root, args.packs_root
    if args.stage == "seal" and (not args.author or not args.blind_reviewer):
        parser.error("seal requires --author and --blind-reviewer")
    if args.stage != "seal" and (args.author is not None or args.blind_reviewer is not None):
        parser.error("role arguments are only valid for seal")
    try:
        if args.stage == "seal":
            manifest, _ = collect_seal(*inputs, {"author": args.author, "blind": args.blind_reviewer})
            write_manifest(args.root / "seal.json", manifest)
        elif args.stage == "freeze":
            manifest = build_freeze(*inputs)
            write_manifest(args.root / "freeze.json", manifest)
        else:
            manifest = verify_frozen(*inputs)
    except ReferenceError as error:
        parser.exit(1, f"semantic reference gate failed ({error})\n")
    except FileExistsError:
        parser.exit(1, "semantic reference gate failed (manifest already exists)\n")
    except FileNotFoundError:
        parser.exit(1, "semantic reference gate failed (required artifact missing)\n")
    except (ValueError, OSError, RuntimeError, ImportError):
        parser.exit(1, "semantic reference gate failed (unable to read or write artifacts)\n")
    documents = manifest["documents"]
    pending = sum(not row.get("resolved", True) for row in documents.values())
    print(f"{args.stage} completed for {len(documents)} documents ({pending} with deferred scopes)")


if __name__ == "__main__":
    main()
