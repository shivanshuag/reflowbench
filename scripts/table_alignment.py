"""Replay conservative row alignment for unresolved native JATS table mappings."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from reflowbench import structure_check
from reflowbench.epub import _label, _tag
from scripts import fresh_structure
from scripts.fresh25_sources import selection_rows
from scripts.matrix_run import artifact, ledger
from scripts.reviewed_comparison import digest, read_json, require, write_new
from scripts.semantic_pilot import bind_output


UNRESOLVED = "unresolved_native_mapping"
PAIRED = "paired_by_ordered_rows"
LIMITS = {
    "scope": "PDF-attested JATS tables left unresolved by the prior diagnostic. Its other decisions are retained.",
    "anchors": "At least two informative exact cell-text rows in order with unchanged original spans. Each row occurs once in each document inventory and anchors cover a strict majority of rows on both sides.",
    "competition": "Any other table in either direction sharing two informative exact cell-text rows blocks pairing, even when spans or numbers elsewhere differ. The original exact matcher has precedence.",
    "numbers": "Exact numeric-bearing cell texts, positions and spans must agree within each interval between anchors. An exact standalone caption at the start is accounted for separately.",
    "differences": "Unanchored rows are compared as ordered intervals. The original structure checker runs on anchor rows for row group, tag and scope. Header reference presence is counted on anchors. Header resolution and unanchored markup are outside this comparison.",
}


def source_rows(table):
    return [tuple((_label(cell["text"]), cell["rowspan"], cell["colspan"])
                  for cell in row["cells"]) for row in table["rows"]]


def native_rows(rows):
    return [tuple((structure_check._value(cell, cell=True),
                   cell.get("rowspan", "1"), cell.get("colspan", "1"))
                  for cell in cells) for _, cells in rows]


def row_text(row):
    return tuple(cell[0] for cell in row)


def informative(key):
    return sum(bool(cell) for cell in key) >= 2 and sum(c.isalnum() for cell in key for c in cell) >= 8


def inventory(tables):
    return Counter(row_text(row) for rows in tables.values() for row in rows)


def numeric_profile(rows):
    profile = []
    for row in rows:
        numbered = []
        for column, (text, rowspan, colspan) in enumerate(row):
            if any(character.isnumeric() for character in text):
                numbered.append((column, rowspan, colspan, text))
        if numbered:
            profile.append(numbered)
    return profile


def paired_rows(source, actual, source_counts, native_counts, caption=None):
    right = {row_text(row): i for i, row in enumerate(actual)}
    anchors = []
    for i, row in enumerate(source):
        key = row_text(row)
        j = right.get(key)
        if (j is not None and informative(key) and source_counts[key] == native_counts[key] == 1
                and actual[j] == row):
            anchors.append((i, j))
    if (len(anchors) < 2 or len(anchors) * 2 <= max(len(source), len(actual) - (caption is not None))
            or any(left[1] >= right[1] for left, right in zip(anchors, anchors[1:]))):
        return {"status": UNRESOLVED, "reason": "insufficient_ordered_unique_rows"}

    intervals = []
    boundaries = [(-1, -1), *anchors, (len(source), len(actual))]
    for (i, j), (k, m) in zip(boundaries, boundaries[1:]):
        first = source[i + 1:k]
        second = [row for offset, row in enumerate(actual[j + 1:m], j + 1) if offset != caption]
        if numeric_profile(first) != numeric_profile(second):
            return {"status": UNRESOLVED, "reason": "numeric_cell_profile_differs"}
        if list(map(row_text, first)) != list(map(row_text, second)):
            intervals.append({"source_rows": list(range(i + 2, k + 1)),
                              "native_rows": [r + 1 for r in range(j + 1, m) if r != caption]})
    return {"status": PAIRED, "anchor_rows": [[i + 1, j + 1] for i, j in anchors],
            "caption_row": None if caption is None else caption + 1, "content_intervals": intervals}


def comparison(table, selected_rows, parents, anchors, *, native_nested):
    """Reuse structural assertions on exactly witnessed rows."""
    indexed = {i - 1: j - 1 for i, j in anchors}
    counts = Counter()

    def report(status, check, **fields):
        if check == "table_cell" and status == "fail":
            for name in ("tag", "rowspan", "colspan", "scope"):
                if fields["expected"][name] != fields["actual"][name]:
                    counts[name] += 1
        elif status != "pass":
            counts[f"{check}_{status}"] += 1

    def outcome(check, condition, source, **fields):
        report("pass" if condition else "fail", check, source=source, **fields)

    # Full-table header references require the original row coordinates. The
    # matching of a reference target outside the anchors has not been checked.
    source_rows = []
    for i in indexed:
        row = table["rows"][i]
        if any(cell["headers"] for cell in row["cells"]):
            counts["source_header_reference_rows"] += 1
        source_rows.append({**row, "cells": [{**cell, "headers": []} for cell in row["cells"]]})
    aligned_rows = [selected_rows[j] for j in indexed.values()]
    counts["native_header_reference_rows"] = sum(any(cell.get("headers", "").split() for cell in cells)
                                                 for _, cells in aligned_rows)

    def anchored_outcome(check, condition, source, **fields):
        if check != "table_headers":
            outcome(check, condition, source, **fields)

    structure_check._compare_table({**table, "rows": source_rows}, aligned_rows,
                                   parents, anchored_outcome, report)
    return {"source_rows": len(table["rows"]), "native_rows": len(selected_rows),
            "source_cells": sum(len(row["cells"]) for row in table["rows"]),
            "native_cells": sum(len(cells) for _, cells in selected_rows),
            "nested": {"source": table["parent_table"] is not None, "native": native_nested},
            "anchor_structure_differences": +counts}


def align_tables(epub, structure, prior):
    eligible = {int(node) for node, result in prior.items() if result["status"] == UNRESOLVED}
    if not eligible:
        return {}
    evidence = {**structure, "sections": [], "figures": []}
    positions, parents, candidates, assets, ancestor = structure_check._index(
        epub, lambda *args, **kwargs: None, hash_images=False)
    tables = {item["node"]: item for item in structure["tables"] if item["tag"] == "table"}
    wrappers = {item["node"]: item for item in structure["tables"] if item["tag"] == "table-wrap"}
    rows = defaultdict(list)
    for row in candidates["tr"]:
        owner = ancestor(row, {"table"})
        cells = [cell for cell in row if cell in positions and _tag(cell) in {"td", "th"}]
        rows[owner].append((row, cells))
    expected = {node: source_rows(table) for node, table in tables.items()}
    native = {positions[table]: native_rows(rows[table]) for table in candidates["table"]}
    elements = {positions[table]: table for table in candidates["table"]}
    left_counts, right_counts = inventory(expected), inventory(native)

    # Test each existing native table in isolation so even ambiguous exact
    # claims reserve it, using the original definition of identity/caption.
    exact_sources, exact_targets = set(), set()
    for position, table in elements.items():
        def collect(status, check, **fields):
            if check == "mapping" and fields.get("reason") != "no exact anchor":
                exact_sources.add(fields["source"])
                exact_targets.add(position)

        structure_check._evaluate(evidence, positions, parents,
                                  defaultdict(list, candidates, table=[table]),
                                  assets, ancestor, collect)

    def keys(tables):
        return {node: {key for row in rows if informative(key := row_text(row))}
                for node, rows in tables.items()}

    forward, reverse = defaultdict(list), defaultdict(list)
    native_keys = keys(native)
    for node, left in keys(expected).items():
        for target, right in native_keys.items():
            if len(left & right) >= 2:
                forward[node].append(target)
                reverse[target].append(node)
    results = {}
    for node in sorted(eligible):
        options = forward[node]
        if node in exact_sources:
            result = {"status": UNRESOLVED, "reason": "exact_anchor_requires_original_review"}
        elif not options:
            result = {"status": UNRESOLVED, "reason": "insufficient_exact_row_overlap"}
        elif len(options) != 1 or len(reverse[options[0]]) != 1:
            result = {"status": UNRESOLVED, "reason": "competing_table"}
        else:
            target, = options
            if target in exact_targets:
                results[str(node)] = {"status": UNRESOLVED, "reason": "native_table_has_exact_claim"}
                continue
            source = tables[node]
            wrapper = wrappers.get(source["wrapper"])
            first_row_text = _label(" ".join(row_text(native[target][0])))
            caption = 0 if wrapper and structure_check._caption_matches(wrapper, first_row_text) else None
            result = paired_rows(expected[node], native[target], left_counts, right_counts, caption)
            if result["status"] == PAIRED:
                table = elements[target]
                result.update(native_spine_node=target,
                              changes=comparison(source, rows[table], parents, result["anchor_rows"],
                                                 native_nested=ancestor(table, {"table"}) is not None))
        results[str(node)] = result
    return results


def assess(selection, lock, archive, baseline, root, runs):
    selection_hash, lock_hash, archive_hash = [digest(path.read_bytes())
                                               for path in (selection, lock, archive)]
    baseline_bytes = baseline.read_bytes()
    diagnostic_hash = digest(Path(__file__).read_bytes())
    published, frozen = (read_json(path.read_bytes()) for path in (archive, lock))
    prior = read_json(baseline_bytes)
    tools = published["tools"]
    require(prior["selection_sha256"] == published["selection_sha256"]
            == frozen["selection_sha256"] == selection_hash
            and prior["reference_lock_sha256"] == published["reference_lock_sha256"] == lock_hash
            and prior["archive_sha256"] == archive_hash and prior["archive_tools"] == tools
            and prior["diagnostic_sha256"] == digest(Path(fresh_structure.__file__).read_bytes()),
            "Baseline provenance differs")
    rows = selection_rows(selection)
    archived = {row["id"]: row for row in published["documents"]}
    baseline_by_id = {row["id"]: row for row in prior["documents"]}
    require(len(archived) == len(published["documents"])
            and len(baseline_by_id) == len(prior["documents"])
            and {row["id"] for row in rows} == archived.keys() == baseline_by_id.keys()
            == frozen["documents"].keys(), "Document inventory differs")
    require({tool: pin["version"] for tool, pin in tools.items()} == frozen["converter_versions"],
            "Converter versions differ")
    records = [{"id": row["id"], "sha256": {"pdf": row["pdf_sha256"]}} for row in rows]
    ledgers = {}
    for tool in tools:
        provenance, ledgers[tool] = ledger(runs / tool, tool, records)
        require(provenance == tools[tool], f"Archived ledger differs for {tool}")

    documents = []
    aggregate = {tool: {"prior": Counter(), "outcomes": Counter(), "unresolved_reasons": Counter()}
                 for tool in tools}
    for row in rows:
        identifier = row["id"]
        source = (root / "sources" / f"{identifier}.{row['source_suffix']}").read_bytes()
        pdf = (root / "pdfs" / f"{identifier}.pdf").read_bytes()
        pin = frozen["documents"][identifier]
        require(digest(pdf) == row["pdf_sha256"] == pin["pdf_sha256"]
                and digest(source) == row["source_sha256"] == pin["source_sha256"],
                f"Archived inputs differ for {identifier}")
        prior_doc = baseline_by_id[identifier]
        structure = None
        if row["source_kind"] == "jats":
            structure, evidence, _ = fresh_structure.article_sources(source, pdf)
            require(evidence["tables"] == prior_doc["sources"]["tables"],
                    f"Baseline table attestation differs for {identifier}")
        document = {"id": identifier, "tools": {}}
        for tool in tools:
            folder = runs / tool
            actual, _ = artifact(folder, identifier, ledgers[tool][identifier])
            previous = prior_doc["tools"][tool]
            require(actual == archived[identifier]["tools"][tool]["artifact"]
                    and actual["status"] == previous["status"],
                    f"Archived artifact differs for {tool}/{identifier}")
            alignments = {}
            if actual["status"] in {"returned", "empty"}:
                epub, _ = bind_output(folder, identifier, actual)
                if structure is not None:
                    old = fresh_structure.check_tables(epub, structure, evidence["tables"])
                    require(json.loads(json.dumps(old)) == previous["tables"],
                            f"Baseline table decisions differ for {tool}/{identifier}")
                    alignments = align_tables(epub, structure, previous["tables"])
                bind_output(folder, identifier, actual)
            current = {}
            for node, prior_result in previous["tables"].items():
                aggregate[tool]["prior"][prior_result["status"]] += 1
                entry = {"previous": prior_result["status"],
                         **alignments.get(node, {"status": prior_result["status"]})}
                aggregate[tool]["outcomes"][entry["status"]] += 1
                if entry["status"] == UNRESOLVED:
                    aggregate[tool]["unresolved_reasons"][entry["reason"]] += 1
                current[node] = entry
            document["tools"][tool] = current
        documents.append(document)
    for tool in tools:
        require(digest((runs / tool / "run.jsonl").read_bytes()) == tools[tool]["ledger_sha256"],
                f"Ledger changed during assessment for {tool}")
    require(digest(Path(__file__).read_bytes()) == diagnostic_hash, "Diagnostic changed during assessment")
    return {"version": 1, "official": False, "selection_sha256": selection_hash,
            "reference_lock_sha256": lock_hash, "archive_sha256": archive_hash,
            "baseline_sha256": digest(baseline_bytes),
            "diagnostic_sha256": diagnostic_hash,
            "limitations": LIMITS, "aggregate": aggregate, "documents": documents}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", default=Path("docs/fresh25-selection.json"), type=Path)
    parser.add_argument("--lock", default=Path("docs/fresh25-lock.json"), type=Path)
    parser.add_argument("--archive", default=Path("docs/fresh25.json"), type=Path)
    for name in ("baseline", "sources", "runs", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)
    report = assess(args.selection, args.lock, args.archive, args.baseline, args.sources, args.runs)
    write_new(args.output, report)
    print(json.dumps(report["aggregate"], indent=2))


if __name__ == "__main__":
    main()
