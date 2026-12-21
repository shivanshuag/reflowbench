"""Build or replay the independently pinned five-document element review."""

import argparse
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from pathlib import Path

from . import layer_reference

BASE_SHA256 = "7004d1575fe53b4a000b98809c7c3d3f5a4fab24b83adce8d5c5e0aaf0f220ca"
MATH = {"display-math", "inline-math"}
OBSERVATIONS = {"confirmed", "corrected", "unresolved", "conflict"}
DECISIONS = {"accepted", "revised", "unresolved"}
HAL_ROLES = {
    "publisher_record_creator", "visible_institutional_credit", "pdf_file_author",
    "repository_owner_account", "pdf_creation_software",
}


def require(condition, field):
    if not condition:
        raise ValueError(field)


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def indexed(rows, fields):
    result = {}
    require(isinstance(rows, list), "expected a list of records")
    for row in rows:
        require(isinstance(row, dict) and all(nonblank(row.get(k)) for k in fields),
                f"invalid record key {fields}")
        key = tuple(row[k] for k in fields)
        require(key not in result, f"duplicate {key}")
        result[key] = row
    return result


def bbox(value):
    require(isinstance(value, list) and len(value) == 4
            and all(type(x) in (int, float) and 0 <= x <= 1 for x in value)
            and value[0] < value[2] and value[1] < value[3], "invalid normalized bounds")
    return tuple(value)


def page(value, pages):
    require(type(value) is int and 1 <= value <= pages, "invalid source page")


def validate_math(record, node, nodes, spans, placements, pages):
    anchor_id = record.get("anchor")
    require(anchor_id == node["anchor"] and anchor_id in nodes, "invalid math anchor")
    anchor = nodes[anchor_id]
    page(record["page"], pages)
    require(record["page"] == node["page"], "math source page differs from reviewed page")
    placement = (record["page"], bbox(record["bbox"]))
    require(placement not in placements, "reused math bounds")
    placements.add(placement)
    start, end = record.get("offset"), record.get("end")
    if node["kind"] == "display-math":
        require(start is None and end is None and "row" not in record,
                "display math cannot carry inline offsets")
        return
    scope = node["scope"]
    cell = ()
    if scope == "table-cell":
        row, col = record.get("row"), record.get("col")
        require(anchor["kind"] == "table" and anchor["page"] == record["page"]
                and type(row) is int and 0 <= row < len(anchor["rows"])
                and type(col) is int and 0 <= col < len(anchor["rows"][row]), "invalid math cell")
        cell = (row, col)
        text = anchor["rows"][row][col]["text"]
        require(text == record.get("cell_text") and nonblank(record.get("source_cell"))
                and text.split() == record["source_cell"].split(), "math cell text mismatch")
    else:
        require("row" not in record and "col" not in record
                and (scope != "caption" or anchor["kind"] == "caption"), "invalid inline scope")
        text = anchor["text"]
    require(type(start) is int and type(end) is int and 0 <= start < end <= len(text)
            and text[start:end] == record.get("span"), "invalid inline math span")
    occupied = spans[(anchor_id, *cell)]
    require(all(end <= left or right <= start for left, right in occupied),
            "overlapping inline math spans")
    occupied.append((start, end))


def inherited_deferrals(semantic, doc):
    rows = load(semantic / "decisions" / f"{doc}.json")["uncertainties"]
    return {key: "source_math_location" for key, value in rows.items()
            if value["status"] == "deferred"}


def apply_review(base, graphs, observations, visual, math, scopes, semantic, text_placements):
    keys = {(doc, n["id"]) for doc, graph in graphs.items() for n in graph["nodes"]}
    require(set(observations) == keys, "observations must partition every frozen graph node")
    require(set(visual) == {key for key in keys if observations[key][0] == "visual"
                            and observations[key][2] == "figure"}, "figure decision coverage")
    require(set(math) == {key for key in keys if observations[key][0] == "math"},
            "math decision coverage")
    blocked = {(doc, category) for doc, pins in base["documents"].items()
               for category in pins["blocked_categories"]}
    require(set(scopes) == {key for key in blocked if key[1] != "math"},
            "inherited scope decision coverage")
    placement_doc = "plos-one-0337884"
    eligible = {n["id"] for n in graphs.get(placement_doc, {}).get("nodes", [])
                if n["bbox"] == [0, 0, 1, 1] and n["kind"] not in MATH}
    require(set(text_placements) == eligible, "unexpected supplemental text placement")
    report, effective = {}, {}
    for doc, graph in graphs.items():
        nodes = {node["id"]: node for node in graph["nodes"]}
        counts = defaultdict(Counter)
        correction_counts, content_scopes, orthography, source_placement = (Counter() for _ in range(4))
        spans, placements = defaultdict(list), set()
        revised, details = [], []
        for node in graph["nodes"]:
            key = (doc, node["id"])
            lane, record, _ = observations[key]
            kind, status = node["kind"], record["status"]
            expected = "math" if kind in MATH else "visual" if kind == "figure" else "text"
            require(lane == expected, f"incorrect review lane for {key}")
            require(status in OBSERVATIONS and all(nonblank(record.get(k)) for k in ("method", "evidence")),
                    f"invalid observation for {key}")
            page(record["page"], graph["pages"])
            current = dict(node)
            decision = visual.get(key) or math.get(key)
            outcome = status
            if decision is not None:
                outcome = decision.get("status")
                require(outcome in DECISIONS and nonblank(decision.get("reason")),
                        f"invalid decision for {key}")
                require(status not in {"unresolved", "conflict"} or outcome != "accepted",
                        f"unadjudicated conflict for {key}")
            if "bbox" in record:
                bbox(record["bbox"])
            if lane == "math":
                candidate = dict(record)
                overrides = decision.get("overrides", {})
                require(isinstance(overrides, dict)
                        and set(overrides) <= {"page", "bbox", "anchor", "offset", "end",
                                                "row", "col", "source_cell", "cell_text", "span"}
                        and bool(overrides) == (outcome == "revised"), f"invalid math overrides for {key}")
                candidate.update(overrides)
                require(candidate["bbox"] != [0, 0, 1, 1], "math placement is still a whole page")
                validate_math(candidate, node, nodes, spans, placements, graph["pages"])
                if outcome != "unresolved":
                    current.update({k: candidate[k] for k in ("page", "bbox", "anchor")})
                    if node["kind"] == "inline-math":
                        current.update(offset=candidate["offset"], end=candidate["end"])
                        if "row" not in candidate and candidate["offset"] != node.get("offset"):
                            correction_counts["changed_non_table_offsets"] += 1
                    if "row" in candidate:
                        correction_counts["table_local_offsets"] += 1
                        current.update(cell={"row": candidate["row"], "col": candidate["col"],
                                             "offset": candidate["offset"], "end": candidate["end"]})
            else:
                require(record["page"] == node["page"], f"source page mismatch for {key}")
            if lane == "text":
                for field in ("scope", "orthography", "source_placement"):
                    require(nonblank(record.get(field)), f"missing text review scope for {key}")
                content_scopes[record["scope"]] += 1
                orthography[record["orthography"]] += 1
                source_placement[record["source_placement"]] += 1
                require(record.get("kind") == kind, f"text kind mismatch for {key}")
                for source_page in record.get("source_pages", []):
                    page(source_page, graph["pages"])
                regions = record.get("source_regions", [])
                require(not regions or len(regions) == len(record.get("source_pages", [])),
                        "unpaired source regions")
                for region in regions:
                    bbox(region)
                if status == "corrected":
                    require(record.get("previous_bbox") == node["bbox"] and "bbox" in record,
                            f"invalid text correction for {key}")
                    current["bbox"] = record["bbox"]
                    correction_counts["text_bounds"] += 1
            if lane == "visual" and decision is not None and outcome != "unresolved":
                equivalent = decision.get("equivalent")
                require(nonblank(equivalent) and nonblank(decision.get("description_source")),
                        f"missing adjudicated equivalent for {key}")
                require(outcome != "accepted" or equivalent == record.get("equivalent"),
                        f"accepted figure equivalent changed for {key}")
                current.update(bbox=record["bbox"], equivalent=equivalent)
            placement = text_placements.get(node["id"]) if doc == placement_doc else None
            if placement is not None:
                require(placement.get("status") in {"confirmed", "unverified"}
                        and nonblank(placement.get("evidence")), f"invalid text placement for {key}")
                page(placement["page"], graph["pages"])
                require(placement["page"] == node["page"], f"text placement page mismatch for {key}")
                if placement.get("bbox") is not None:
                    bbox(placement["bbox"])
                regions = placement.get("source_regions", [])
                require(isinstance(regions, list), "invalid supplemental source regions")
                locations = set()
                for region in regions:
                    page(region["page"], graph["pages"])
                    pair = (region["page"], bbox(region["bbox"]))
                    require(pair not in locations, "repeated supplemental source region")
                    locations.add(pair)
                if locations:
                    require((placement["page"], bbox(placement["bbox"])) in locations,
                            "primary placement missing from supplemental source regions")
                if placement["status"] == "confirmed":
                    require(placement.get("bbox") is not None and placement["bbox"] != [0, 0, 1, 1],
                            f"confirmed text placement lacks bounded source region for {key}")
                    require(current["bbox"] == node["bbox"], f"competing placement for {key}")
                    current["bbox"] = placement["bbox"]
            changes = {k: current[k] for k in current if current[k] != node.get(k)}
            current["element_review"] = {
                "lane": lane, "status": outcome, "observation": record, "decision": decision,
                "supplemental_placement": placement,
                "original_fields": {k: node[k] for k in changes if k in node},
                "added_fields": sorted(changes.keys() - node.keys()),
            }
            revised.append(current)
            counts[lane][outcome] += 1
            if outcome in {"unresolved", "conflict"}:
                details.append({"node": node["id"], "kind": kind, "status": outcome})
        scope_summary = {}
        scope_limit_counts = {}
        local_scopes = {}
        for (scope_doc, category), scope in scopes.items():
            if scope_doc != doc:
                continue
            limits = scope.get("limits")
            require(scope.get("status") in {"resolved", "unresolved"} and nonblank(scope.get("reason"))
                    and isinstance(limits, list) and limits and all(map(nonblank, limits)),
                    f"invalid scope decision {doc}/{category}")
            if category == "metadata":
                roles = indexed(scope.get("roles"), ("role",))
                require(roles.keys() == {(role,) for role in HAL_ROLES}
                        and all(nonblank(r.get("name")) and nonblank(r.get("evidence"))
                                for r in roles.values()), "incomplete HAL provenance roles")
            require(category not in {"figures", "accessibility"} or scope["status"] != "resolved"
                    or not any(detail["kind"] == "figure" for detail in details),
                    f"resolved figure scope has unresolved figure decisions for {doc}")
            scope_summary[category] = scope["status"]
            scope_limit_counts[category] = len(limits)
            local_scopes[category] = scope
        pins = base["documents"][doc]
        deferrals = inherited_deferrals(semantic, doc)
        require(len(deferrals) == pins["semantic_deferred"]["uncertainties"],
                "inherited semantic defer count mismatch")
        broad_before = [n["id"] for n in graph["nodes"] if n["kind"] not in MATH
                        and n["bbox"] == [0, 0, 1, 1]]
        broad_after = [n["id"] for n in revised if n["id"] in broad_before
                       and n["bbox"] == [0, 0, 1, 1]]
        active_uncertainties = graph["uncertainties"]
        if doc == "plos-one-0337884":
            unresolved_math = any(d["kind"] in MATH for d in details)
            scope_summary["math"] = "unresolved" if unresolved_math else "resolved"
            deferrals = {key: "unresolved" if unresolved_math else "resolved_by_source_math_locations"
                         for key in deferrals}
            if "final:1" in deferrals:
                deferrals["final:1"] = (
                    "unresolved" if unresolved_math or broad_after else "resolved_in_effective_overlay"
                )
            active_uncertainties = [
                text for i, text in enumerate(graph["uncertainties"])
                if deferrals.get(f"final:{i}") == "unresolved"
            ]
        report[doc] = {
            "whole_page_nonmath_nodes_before": len(broad_before),
            "whole_page_nonmath_nodes_remaining": broad_after,
            "node_count": len(nodes), "counts": counts,
            "correction_counts": correction_counts,
            "content_scopes": content_scopes,
            "orthography": orthography,
            "source_placement": source_placement,
            "prior_blind_mapping": pins["discovery"], "unresolved_nodes": details,
            "scope_decisions": scope_summary, "scope_limit_counts": scope_limit_counts,
            "inherited_semantic_deferrals": deferrals,
            "inherited_blocked_categories": pins["blocked_categories"],
            "inherited_semantic_deferred_counts": pins["semantic_deferred"],
        }
        effective[doc] = {**graph, "nodes": revised, "uncertainties": active_uncertainties,
                          "element_review": {
            "base_layer_freeze_sha256": BASE_SHA256, "scopes": local_scopes,
            "historical_uncertainties": graph["uncertainties"],
            "summary": report[doc], "verification": "element observations only",
        }}
    return report, effective


def verify_inputs(root, review, files):
    expected = load(review / "text/sources.json")
    for name, checksum in expected.items():
        source = root / name
        require(source.is_relative_to(root) and ".." not in Path(name).parts and digest(source) == checksum,
                f"publisher/source pin differs: {name}")
        files.add(source)
    lanes = (review, *(review / lane for lane in ("text", "math", "visual", "decision")))
    for manifest in sorted(path for lane in lanes for path in lane.glob("*.sha256")):
        files.add(manifest)
        for line in manifest.read_text().splitlines():
            checksum, name = line.split(maxsplit=1)
            name = name.removeprefix("*")
            paths = [folder / name for folder in (manifest.parent, review, root)]
            existing = {path for path in paths if path.is_file()}
            matching = {path for path in existing if path.is_relative_to(root) and ".." not in path.relative_to(root).parts
                        and digest(path) == checksum}
            require(len(matching) == 1, f"observation pin differs: {manifest.name}: {name}")
            files.update(matching)


def verify_lock(root, lock, public, lock_sha256):
    require(lock_sha256 and digest(lock) == lock_sha256, "independent lock hash mismatch")
    previous = load(lock)
    for name, checksum in previous["inputs"].items():
        location = root / name
        require(location.is_relative_to(root) and ".." not in Path(name).parts and digest(location) == checksum,
                f"locked input differs: {name}")
    require(digest(public) == previous["public_report_sha256"], "public report hash mismatch")
    return previous


def review_elements(root, *, seal=False, lock_sha256=None, write_effective=True):
    """Verify pinned observations and return the public metadata report."""
    root = Path(root).resolve()
    work = root / "work"
    review = work / "recheck5"
    layers = work / "layers5"
    semantic = work / "semantic5"
    pdfs = work / "review-02/candidates/pdfs"
    packs = work / "pilot50/packs"
    lock = review / "lock.json"
    public = root / "docs/elements5.json"
    require(digest(layers / "freeze.json") == BASE_SHA256, "unexpected layer freeze")
    if seal:
        require(not lock.exists(), "review lock already exists")
    else:
        previous = verify_lock(root, lock, public, lock_sha256)
    base = layer_reference.verify_frozen(layers, semantic, pdfs, packs)
    graphs = {doc: load(semantic / "final" / f"{doc}.json") for doc in base["documents"]}
    kinds = {(doc, n["id"]): n["kind"] for doc, graph in graphs.items() for n in graph["nodes"]}
    observations = {}
    files = {layers / "freeze.json", semantic / "freeze.json"}
    for lane in ("text", "math", "visual", "decision"):
        files.update(path for path in (review / lane).rglob("*")
                     if path.is_file() and "__pycache__" not in path.parts)
        if lane == "decision":
            continue
        for key, record in indexed(load(review / lane / "records.json"), ("doc", "node")).items():
            require(key in kinds and key not in observations, f"unknown or repeated review key: {key}")
            observations[key] = (lane, record, kinds[key])
    verify_inputs(root, review, files)
    decisions = review / "decision"
    report, effective = apply_review(
        base, graphs, observations,
        indexed(load(decisions / "visual.json"), ("doc", "node")),
        indexed(load(decisions / "math.json"), ("doc", "node")),
        indexed(load(decisions / "scopes.json"), ("doc", "category")),
        semantic, load(review / "text/placements.json"),
    )
    public_report = {
        "version": 1, "base_layer_freeze_sha256": BASE_SHA256,
        "scope": "Element observations and adjudicated corrections. Reading order, relations, "
                 "and general graph completeness are outside this assessment.",
        "documents": report,
    }
    report_bytes = encoded(public_report)
    manifest = {
        "version": 1, "inputs": {path.relative_to(root).as_posix(): digest(path) for path in sorted(files)},
        "public_report_sha256": sha256(report_bytes).hexdigest(),
        "effective_sha256": {doc: sha256(encoded(graph)).hexdigest()
                             for doc, graph in effective.items()},
    }
    if seal:
        with lock.open("xb") as stream:
            stream.write(encoded(manifest))
        public.write_bytes(report_bytes)
    else:
        require(manifest == previous, "review replay differs from lock")
    if write_effective:
        output = review / "effective"
        output.mkdir(exist_ok=True)
        for doc, graph in effective.items():
            path = output / f"{doc}.json"
            payload = encoded(graph)
            if not path.exists() or path.read_bytes() != payload:
                temporary = path.with_suffix(".json.tmp")
                temporary.write_bytes(payload)
                temporary.replace(path)
    return public_report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--seal", action="store_true")
    mode.add_argument("--lock-sha256")
    args = parser.parse_args(argv)
    try:
        report = review_elements(args.root, seal=args.seal, lock_sha256=args.lock_sha256)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"element review: {error}\n")
    print(f"Reviewed {sum(doc['node_count'] for doc in report['documents'].values())} nodes")
    print(f"Lock SHA-256 {digest(args.root / 'work/recheck5/lock.json')}")


if __name__ == "__main__":
    main()
