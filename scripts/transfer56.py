"""Replay the frozen diagnostics on the Round 56 source selection."""

import argparse
from collections import Counter
from itertools import product
from pathlib import Path
import re
import unicodedata

import pymupdf

from scripts import fresh25, fresh_structure, reassess, table_alignment
from scripts.matrix_run import STATUSES, artifact, ledger
from scripts.reviewed_comparison import digest, read_json, require, write_new
from scripts.semantic_pilot import bind_output


TEXT_AXES = {"prose": "prose", "inline_math_joint": "inline_math"}
OBJECT_STATUSES = {
    "table": ("native_structure_match", "native_structure_mismatch", "native_structure_review",
              "no_native_table", table_alignment.UNRESOLVED, table_alignment.PAIRED),
    "figure": ("exact_embedded_raster", "exact_pixels", "no_plausible_raster", "ambiguous", "review"),
}
ABSTENTIONS = ("uncovered", "unreadable_spine", "refused", "error", "timeout")
SCORED = {"returned", "empty"}
# The legacy score lock predates these diagnostics. Pin their f5542e7 bytes here.
DIAGNOSTIC_PINS = {
    "scripts.reassess": "08f70171d4a84b317e28b5a2697f4d1fc0a1622c2600fb0d7748e53d13452068",
    "scripts.fresh_structure": "1d7b9817aefb6f7fba6253bc9c57281fbc6545805100c687e176170499d4a2f8",
    "scripts.book_structure": "ddfe852f1d71370477a8fdcb3495245b88879f88dbff358b7147ebff17ebe6c0",
    "scripts.table_alignment": "5808622c80752f013605271bbc5c864467a5935f2425c9642df66ee42931240c",
    "scripts.visual_sources": "a1f6cf70dafb7bfef1e34b4a6874e476ddc406f4df6224c2dc26adac02e6af8a",
    "reflowbench.math_reassessment": "9f4a8585a1d7ac7fbea34b9d76d84798e1a35eff40a957d12b8e3b06853d96b8",
    "reflowbench.prose_reassessment": "bc832a67d996a3a845377eb39f3739ec2c24fa0aa47d7520e7414f99b1aa7895",
    "reflowbench.visual_match": "69b821c3106a7a633b7523ff49f3167634e7b4d9e01d31e36f77f9dce29f7410",
}
SCRIPT_CODES = {
    "ARABIC": "Arab", "BENGALI": "Beng", "CANADIAN": "Cans", "CJK": "Hani",
    "CYRILLIC": "Cyrl", "DEVANAGARI": "Deva", "ETHIOPIC": "Ethi", "GREEK": "Grek",
    "HANGUL": "Hang", "HEBREW": "Hebr", "HIRAGANA": "Hira", "KATAKANA": "Kana",
    "LATIN": "Latn", "THAI": "Thai",
}


def sample_cases(population):
    groups = {
        (axis, before, after): {"axis": axis, "before": before, "after": after, "population": 0}
        for axis in TEXT_AXES.values() for before, after in product(fresh25.STATES, repeat=2)
    }
    groups.update({
        (axis, status): {"axis": axis, "status": status, "population": 0}
        for axis, statuses in OBJECT_STATUSES.items() for status in (*statuses, *ABSTENTIONS)
    })
    for case in population:
        axis, tool, document, obligation = reassess.identity(case)
        key = ((axis, case["before"], case["after"]) if axis in TEXT_AXES.values()
               else (axis, case["status"]))
        require(key in groups, f"Unknown sample group {key}")
        group = groups[key]
        rank = digest("|".join(("rb56", axis, tool, document, obligation)).encode("utf-8"))
        group["population"] += 1
        if "draw" not in group or rank < group["draw"]["sha256"]:
            group["draw"] = {**case, "sha256": rank}
    return list(groups.values())


def index_report(report, expected, name):
    rows = report["documents"]
    indexed = {row["id"]: row for row in rows}
    require(len(rows) == len(indexed) and indexed.keys() == expected,
            f"{name} document inventory differs")
    require(all(row["tools"].keys() == set(reassess.TOOLS) for row in rows),
            f"{name} document tools differ")
    return indexed


def check_code(pins):
    root = Path(__file__).resolve().parents[1]
    require(pins, "Frozen code inventory is empty")
    for name, pin in pins.items():
        require(re.fullmatch(r"(?:scripts|reflowbench)(?:\.[a-z_][a-z0-9_]*)+", name),
                f"Invalid frozen module name {name}")
        path = root.joinpath(*name.split(".")).with_suffix(".py")
        require(path.is_file() and digest(path.read_bytes()) == pin, f"Frozen code differs for {name}")


def load_inputs(selection, sources, frozen):
    field = "scoring_code_sha256"
    check_code(frozen[field])
    rows, references, rebuilt = fresh25.frozen_inputs(selection, sources)
    require({key: value for key, value in rebuilt.items() if key != field}
            == {key: value for key, value in frozen.items() if key != field},
            "Frozen selection or source inventory differs")
    return rows, references


def script_codes(text):
    return sorted({SCRIPT_CODES[name] for char in set(text) if char.isalpha()
                   if (name := unicodedata.name(char, "").split(" ", 1)[0]) in SCRIPT_CODES})


def layout(row, document):
    if row.get("layout"):
        return row["layout"]
    if row["source_kind"] != "jats":
        return row["stratum"]
    candidates = row.get("layout_evidence", {}).get("two_column_candidates")
    if candidates is not None:
        return "multicolumn" if candidates else "no-multicolumn-evidence"
    for page in document:
        width = page.rect.width
        blocks = [item[:4] for item in page.get_text("blocks")
                  if item[6] == 0 and len(item[4]) >= 90 and item[2] - item[0] >= .24 * width]
        left = [(top, bottom) for _, top, right, bottom in blocks if right < .55 * width]
        right = [(top, bottom) for start, top, _, bottom in blocks if start > .42 * width]
        if any(min(a[1], b[1]) - max(a[0], b[0]) > 25 for a, b in product(left, right)):
            return "multicolumn"
    return "no-multicolumn-evidence"


def object_cases(identifier, tools, sources, outputs, aligned, *, table_id="node"):
    for axis in OBJECT_STATUSES:
        field = axis + "s"
        id_field = table_id if axis == "table" else "node"
        source = {str(item[id_field]): item for item in sources[field]}
        require(len(source) == len(sources[field]), f"Duplicate {axis} IDs for {identifier}")
        supported = "pdf_attested" if axis == "table" else "pdf_crop_proposed"
        require(all(item["status"] in {supported, "uncovered"} for item in source.values()),
                f"Unknown source {axis} status for {identifier}")
        eligible = {node for node, item in source.items() if item["status"] == supported}
        for tool, artifact_pin in tools.items():
            output = outputs[tool]
            status = artifact_pin["status"]
            require(output["status"] == status, f"Structure artifact differs for {tool}/{identifier}")
            decisions = output[field]
            expected = eligible if status in SCORED else set()
            require(decisions.keys() == expected, f"{axis} inventory differs for {tool}/{identifier}")
            final = decisions
            if aligned is not None and axis == "table":
                final = aligned[tool]
                require(final.keys() == decisions.keys() and all(
                    value["previous"] == decisions[node]["status"] for node, value in final.items()
                ), f"Table alignment inventory differs for {tool}/{identifier}")
            for node, item in source.items():
                if node in final:
                    outcome = final[node]["status"]
                else:
                    outcome = "uncovered" if item["status"] == "uncovered" else status
                yield {"axis": axis, "tool": tool, "document_id": identifier,
                       "obligation_id": node, "status": outcome}


def run(selection, lock, sources, runs, archive, articles, books, alignment):
    paths = {"selection": selection, "lock": lock, "archive": archive,
             "articles": articles, "books": books, "alignment": alignment}
    inputs = {name: path.read_bytes() for name, path in paths.items()}
    pins = {name: digest(data) for name, data in inputs.items()}
    frozen, published, article, book, aligned = (
        read_json(inputs[key]) for key in ("lock", "archive", "articles", "books", "alignment")
    )
    require(all(report["selection_sha256"] == pins["selection"] for report in
                (frozen, published, article, book, aligned))
            and all(report["reference_lock_sha256"] == pins["lock"] for report in
                    (published, article, book, aligned))
            and all(report["archive_sha256"] == pins["archive"] for report in (article, book, aligned))
            and aligned["baseline_sha256"] == pins["articles"], "Report SHA-256 bindings differ")
    check_code(DIAGNOSTIC_PINS)
    require(article["diagnostic_sha256"] == DIAGNOSTIC_PINS[fresh_structure.__name__]
            and aligned["diagnostic_sha256"] == DIAGNOSTIC_PINS[table_alignment.__name__],
            "Structure diagnostic code differs")
    rows, references = load_inputs(selection, sources, frozen)
    ids = references.keys()
    published_by_id = index_report(published, ids, "Archived")
    article_by_id = index_report(article, ids, "Article")
    aligned_by_id = index_report(aligned, ids, "Alignment")
    book_ids = {row["id"] for row in rows if row["source_kind"] == "html" and row["stratum"] == "open-book"}
    book_by_id = index_report(book, book_ids, "Book")
    tools = published["tools"]
    require(article["archive_tools"] == book["archive_tools"] == tools
            and {tool: pin["version"] for tool, pin in tools.items()} == frozen["converter_versions"],
            "Archived converter versions differ")
    binding_rows = [{"id": row["id"], "sha256": {"pdf": row["pdf_sha256"]}} for row in rows]
    ledgers = {}
    for tool in reassess.TOOLS:
        provenance, ledgers[tool] = ledger(runs / tool, tool, binding_rows)
        require(tools[tool] == provenance, f"Archived ledger differs for {tool}")

    records, changes, population = {}, [], []
    coverage = {}
    for row in rows:
        identifier = row["id"]
        ref = references[identifier]
        inventory = frozen["documents"][identifier]
        archived = published_by_id[identifier]
        require(archived["reference"] == inventory, f"Archived reference differs for {identifier}")
        pdf = (sources / "pdfs" / f"{identifier}.pdf").read_bytes()
        require(digest(pdf) == inventory["pdf_sha256"], f"PDF changed for {identifier}")
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            pages = [page.get_text() for page in document]
            coverage[identifier] = {"layout": layout(row, document), "publisher": row["publisher"],
                                    "scripts": script_codes("".join(pages))}
        obligation_scripts = {node["id"]: script_codes(node["text"]) for node in ref["prose"]}
        obligation_scripts.update({
            node["id"]: script_codes(node["text"])
            for node in ref["math"] if node["kind"] == "paragraph"
        })
        obligation_scripts.update({
            node["id"]: obligation_scripts[node["anchor"]]
            for node in ref["math"] if node["kind"] == "inline-math"
        })
        outputs, bound_tools = {}, {}
        records[identifier] = outputs
        for tool in reassess.TOOLS:
            folder = runs / tool
            archived_tool = archived["tools"][tool]
            bound, _ = artifact(folder, identifier, ledgers[tool][identifier])
            require(bound == archived_tool["artifact"] and bound["status"] in STATUSES,
                    f"Archived artifact differs for {tool}/{identifier}")
            bound_tools[tool] = bound
            status = bound["status"]
            comparisons = {}
            if status in SCORED:
                epub, _ = bind_output(folder, identifier, bound)
                # Fresh25 scores emitted EPUBs even when their extracted text is empty.
                baseline = reassess.baseline_fresh(epub, archived_tool["scores"], ref, pages, "returned")
                comparisons = reassess.artifact_assessment(epub, status, ref, pages, baseline)
                bind_output(folder, identifier, bound)
            report = {"status": status, "artifact": bound, "before": {}, "after": {}, "unavailable": {}}
            outputs[tool] = report
            for metric in reassess.METRICS:
                pairs, evidence = comparisons.get(metric, ({}, {}))
                report["before"][metric] = fresh25.distribution(before for before, _ in pairs.values())
                report["after"][metric] = fresh25.distribution(after for _, after in pairs.values())
                report["unavailable"][metric] = inventory["prose" if metric == "prose" else "inline_math"] - len(pairs)
                for node, (before, after) in pairs.items():
                    case = {"axis": "prose" if metric == "prose" else "inline_math", "tool": tool,
                            "document_id": identifier, "obligation_id": node, "before": before, "after": after}
                    if before != after:
                        reason = evidence[node]["evidence"]
                        changes.append({**case, "metric": metric,
                                        "evidence": reason["status"] if isinstance(reason, dict) else reason})
                    if metric in TEXT_AXES:
                        population.append({**case, "scripts": obligation_scripts[node]})
        structure = article_by_id[identifier]
        if row["source_kind"] == "jats":
            require(all(len(structure["sources"][field]) == inventory["evidence"][f"source_{field}"]
                        for field in ("tables", "figures")), f"Article source inventory differs for {identifier}")
        population.extend(object_cases(identifier, bound_tools, structure["sources"], structure["tools"],
                                       aligned_by_id[identifier]["tools"]))
        if identifier in book_by_id:
            structure = book_by_id[identifier]
            require(all(len(structure[field]) == inventory["evidence"][f"source_{field}"]
                        for field in ("tables", "figures")), f"Book source inventory differs for {identifier}")
            population.extend(object_cases(identifier, bound_tools, structure, structure["tools"],
                                           None, table_id="id"))

    common = [key for key, row in records.items() if all(item["status"] in SCORED for item in row.values())]
    require(common == published["common_scored"]["ids"], "Common EPUB set differs")
    for tool, pin in tools.items():
        require(digest((runs / tool / "run.jsonl").read_bytes()) == pin["ledger_sha256"],
                f"Ledger changed during replay for {tool}")
    require(all(digest(path.read_bytes()) == pins[name] for name, path in paths.items()),
            "A pinned input report changed during replay")
    check_code(DIAGNOSTIC_PINS)
    samples = sample_cases(population)
    counts = {field: Counter() for field in ("scripts", "publisher", "layout")}
    for group in samples:
        if "draw" in group:
            draw = group["draw"]
            info = coverage[draw["document_id"]]
            draw.update(publisher=info["publisher"], layout=info["layout"],
                        scripts=draw.get("scripts", info["scripts"]))
            counts["scripts"].update(draw["scripts"])
            for field in ("publisher", "layout"):
                counts[field][draw[field]] += 1
    return {
        "version": 1, "cohort": "rb56", "official": False, "input_sha256": pins,
        "diagnostic_code_sha256": DIAGNOSTIC_PINS, "documents": records,
        "all": reassess.aggregate(records, records),
        "common": {"ids": common, "tools": reassess.aggregate(records, common)},
        "changes": changes, "sample": samples, "sample_coverage": counts,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("selection", "lock", "sources", "runs", "archive", "articles", "books", "alignment", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    args = vars(parser.parse_args(argv))
    output = args.pop("output")
    require(not output.exists(), "Output path must be new")
    write_new(output, run(**args))


if __name__ == "__main__":
    main()
