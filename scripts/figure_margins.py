"""Replay an exploratory edge-strip diagnostic on pinned Round 56 articles."""

import argparse
from collections import Counter, defaultdict
from io import BytesIO
import json
from pathlib import Path

import PIL
import pymupdf

from reflowbench import figure_margins, visual_match
from scripts import fresh_structure
from scripts.fresh25_sources import selection_rows
from scripts.matrix_run import artifact, ledger
from scripts.reviewed_comparison import digest, read_json, require, write_new
from scripts.transfer56 import DIAGNOSTIC_PINS, check_code, index_report


def assess(selection, lock, archive, articles, sources, runs):
    inputs = {"selection": selection, "reference_lock": lock, "archive": archive, "articles": articles}
    data = {name: path.read_bytes() for name, path in inputs.items()}
    pins = {name: digest(payload) for name, payload in data.items()}
    frozen, published, baseline = (read_json(data[key]) for key in ("reference_lock", "archive", "articles"))
    require(all(report["selection_sha256"] == pins["selection"]
                for report in (frozen, published, baseline))
            and all(report["reference_lock_sha256"] == pins["reference_lock"]
                    for report in (published, baseline))
            and baseline["archive_sha256"] == pins["archive"], "Round 56 report pins differ")
    code = {name: DIAGNOSTIC_PINS[name] for name in
            ("scripts.fresh_structure", "scripts.visual_sources", "reflowbench.visual_match")}
    require(baseline["diagnostic_sha256"] == code["scripts.fresh_structure"]
            and baseline["pdf_library_version"] == pymupdf.__version__, "Round 56 crop setup differs")
    check_code(code)

    rows = selection_rows(selection)
    ids = {row["id"] for row in rows}
    require(ids == frozen["documents"].keys(), "Round 56 lock document inventory differs")
    archived = index_report(published, ids, "Archive")
    reports = index_report(baseline, ids, "Article")
    tools = published["tools"]
    require(tools == baseline["archive_tools"]
            and {tool: pin["version"] for tool, pin in tools.items()} == frozen["converter_versions"],
            "Round 56 converter versions differ")
    bindings = [{"id": row["id"], "sha256": {"pdf": row["pdf_sha256"]}} for row in rows]
    ledgers = {}
    for tool in tools:
        provenance, ledgers[tool] = ledger(runs / tool, tool, bindings)
        require(provenance == tools[tool], f"Converter ledger differs for {tool}")

    results = {}
    counts = {tool: Counter() for tool in tools}
    for row in rows:
        if row["source_kind"] != "jats":
            continue
        identifier = row["id"]
        report = reports[identifier]
        baseline_rows = {tool: report["tools"][tool]["figures"] for tool in tools}
        eligible = {tool for tool, figures in baseline_rows.items()
                    if any(result["status"] == "no_plausible_raster" for result in figures.values())}
        if not eligible:
            continue
        pdf = (sources / "pdfs" / f"{identifier}.pdf").read_bytes()
        xml = (sources / "sources" / f"{identifier}.{row['source_suffix']}").read_bytes()
        source_pin = frozen["documents"][identifier]
        require(digest(pdf) == row["pdf_sha256"] == source_pin["pdf_sha256"]
                and digest(xml) == row["source_sha256"] == source_pin["source_sha256"],
                f"Source digest differs for {identifier}")
        _, source, references = fresh_structure.article_sources(xml, pdf)
        require(source["figures"] == report["sources"]["figures"], f"Figure crops differ for {identifier}")
        results[identifier] = {}
        for tool in sorted(eligible):
            actual, _ = artifact(runs / tool, identifier, ledgers[tool][identifier])
            require(actual == archived[identifier]["tools"][tool]["artifact"]
                    and actual["status"] == report["tools"][tool]["status"],
                    f"Artifact differs for {tool}/{identifier}")
            epub = (runs / tool / f"{identifier}.epub").read_bytes()
            require(digest(epub) == actual["epub_sha256"], f"EPUB differs for {tool}/{identifier}")
            figures, inventory = fresh_structure.check_figures(BytesIO(epub), references)
            require({str(node): result for node, result in figures.items()} == baseline_rows[tool]
                    and inventory == report["tools"][tool]["raster_inventory"],
                    f"Figure baseline differs for {tool}/{identifier}")
            images, _ = visual_match.spine_images(BytesIO(epub), keep_pixels=True)
            outcomes = figure_margins.diagnose(references, images, figures)
            nodes = defaultdict(list)
            suggestions = {}
            for node, outcome in outcomes.items():
                label = outcome["outcome"]
                nodes[label].append(node)
                counts[tool][label] += 1
                if label == "suggest_review":
                    suggestions[node] = {key: value for key, value in outcome.items() if key != "outcome"}
            results[identifier][tool] = {"epub_sha256": actual["epub_sha256"],
                                        "nodes": dict(nodes), "suggestions": suggestions}

    for tool, count in counts.items():
        expected = baseline["aggregate"]["tool_outcomes"][tool]["figures"].get("no_plausible_raster", 0)
        require(count.total() == expected, f"Eligible figure count differs for {tool}")

    return {"version": 1, "official": False, "input_sha256": pins, "archive_tools": tools,
            "pdf_library_version": pymupdf.__version__, "pillow_version": PIL.__version__,
            "counts": {tool: {"eligible": count.total(), **count} for tool, count in counts.items()},
            "documents": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("selection", "lock", "articles"):
        parser.add_argument(f"--{name}", type=Path, default=Path(f"docs/round56-{name}.json"))
    parser.add_argument("--archive", type=Path, default=Path("docs/round56-strict.json"))
    for name in ("sources", "runs", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)
    report = assess(args.selection, args.lock, args.archive, args.articles, args.sources, args.runs)
    write_new(args.output, report)
    print(json.dumps(report["counts"], indent=2))


if __name__ == "__main__":
    main()
