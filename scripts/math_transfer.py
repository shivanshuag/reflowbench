"""Convert and score the source-pinned non-PLOS inline-math transfer sample."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from urllib.request import urlopen
from xml.etree import ElementTree as ET

import pymupdf

from reflowbench.dense_math import assess_dense_math
from reflowbench.reflow_controls import score_placements
from scripts.dense_math import compare, merge_verdicts, public_groups, summarize, transitions
from scripts.calibration_controls import MATH_AXES
from scripts.fresh_run import VERSIONS, run_engine
from scripts.matrix_run import artifact, ledger
from scripts.prospective20 import TOOLS, article_reference, report_references
from scripts.prospective_convert import converter_commands
from scripts.reviewed_comparison import digest, read_json, require, write_new
from scripts.semantic_pilot import bind_output

SELECTION = Path("docs/math-transfer-selection.json")
SELECTION_PIN = "f69ee28cd12bb1e65938fff0b1f9d478f3c94677e50ce1158ac449be874d3167"
SCORER_REVISION = "c98dfa4ea7c92deeebb1ecf9dda5b00fd9a97ccd"


def read_selection(path):
    data = path.read_bytes()
    require(digest(data) == SELECTION_PIN, "Math transfer selection SHA-256 differs")
    selection = read_json(data)
    require(selection["version"] == 1 and selection["scorer_revision"] == SCORER_REVISION,
            "Invalid math transfer selection")
    return selection["documents"]


def input_bytes(root, row, role, download=False):
    folder, extension = {"pdf": ("pdfs", "pdf"), "source": ("sources", "xml")}[role]
    identifier = row["id"]
    path = root / folder / f"{identifier}.{extension}"
    fetch = download and not path.exists() and not path.is_symlink()
    if fetch:
        with urlopen(row[f"{role}_url"], timeout=60) as response:
            data = response.read()
    else:
        data = path.read_bytes()
    require(digest(data) == row[f"{role}_sha256"], f"Pinned {role} differs for {identifier}")
    if fetch:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
    return data


def load_references(root, rows, download=False):
    require(pymupdf.__version__ == VERSIONS["pymupdf"], f"Expected PyMuPDF {VERSIONS['pymupdf']}")
    references = {}
    for row in rows:
        identifier = row["id"]
        pdf = input_bytes(root, row, "pdf", download)
        source = input_bytes(root, row, "source", download)
        metadata = ET.fromstring(source).find("./front/article-meta")
        require(metadata is not None
                and metadata.findtext("./article-id[@pub-id-type='doi']") == row["doi"]
                and metadata.findtext("./article-id[@pub-id-type='pmcid']", "").lower() == identifier
                and row["license_url"] in {node.text for node in metadata.findall(".//{*}license_ref")},
                f"JATS identity or license differs for {identifier}")
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            pages = [page.get_text() for page in document]
        prose, math, evidence = article_reference(source, pages)
        anchors = Counter(node["anchor"] for node in math if node["kind"] == "inline-math")
        dense = [count for count in anchors.values() if count >= 2]
        require(sum(anchors.values()) == row["inline_math"]
                and len(dense) == row["dense_paragraphs"] and sum(dense) == row["dense_inline_math"],
                f"PDF-confirmed formula inventory differs for {identifier}")
        references[identifier] = {"prose": prose, "math": math, "evidence": evidence}
    return references


def convert(args, rows):
    load_references(args.root, rows)
    commands = converter_commands(args.calibre, args.vermicell_repo)
    # The converter runs in an isolated working directory. Execute this
    # standalone adapter by path so its import does not depend on that cwd.
    adapter = Path(__file__).resolve().with_name("local_tools.py")
    commands["pymupdf"] = [sys.executable, str(adapter), "pymupdf", "{input}", "{output}"]
    for tool in TOOLS:
        folder = args.runs / tool
        require(not folder.exists() and not folder.is_symlink(), f"Output already exists for {tool}")
    args.runs.mkdir(parents=True, exist_ok=True)
    inputs = [{"id": row["id"], "source_sha256": {"pdf": row["pdf_sha256"]}} for row in rows]
    with ThreadPoolExecutor(max_workers=len(TOOLS)) as pool:
        jobs = [pool.submit(run_engine, tool, commands[tool], args.runs, args.root / "pdfs", inputs)
                for tool in TOOLS]
        for job in jobs:
            job.result()
    load_references(args.root, rows)


def assess(epub, nodes, *, meaning_diagnostics=False):
    graph = {"nodes": nodes}
    anchors = {node["id"]: node["anchor"] for node in nodes if node["kind"] == "inline-math"}
    baseline = score_placements(epub, graph, objective=True, exact_prose_windows=True,
                                text_prose_windows=True, meaning_diagnostics=meaning_diagnostics)
    additions = assess_dense_math(epub, graph, baseline, meaning_diagnostics=meaning_diagnostics)
    before = {slot: {axis: row[axis] for axis in MATH_AXES} for slot, row in baseline.items()}
    proposed = {slot: {axis: row[axis] for axis in MATH_AXES} for slot, row in additions["slots"].items()}
    slots = compare(before, merge_verdicts(before, proposed), set(anchors))
    result = {"expected": len(anchors), "slots": slots, "transitions": transitions(slots),
              "groups": public_groups(additions["groups"], anchors, slots)}
    if meaning_diagnostics:
        result["meaning"] = {
            slot: additions["slots"].get(slot, baseline[slot]).get("meaning", {"status": "unknown"})
            for slot in slots
        }
    return result


def scoring_code():
    """Record the loaded repository modules independently of the comparison revision."""
    files = {name: Path(module.__file__) for name, module in tuple(sys.modules.items())
             if name.startswith(("reflowbench.", "scripts."))
             and getattr(module, "__file__", None) and module.__file__.endswith(".py")}
    files["scripts.math_transfer"] = Path(__file__)
    return {name: digest(path.read_bytes()) for name, path in sorted(files.items())}


def score(runs, rows, references, *, meaning_diagnostics=False):
    proof = report_references(rows, references)
    expected = sum(row["inline_math"] for row in rows)
    documents = {identifier: {"reference": proof[identifier], "tools": {}}
                 for identifier in references}
    tools = {}
    records = [{"id": row["id"], "sha256": {"pdf": row["pdf_sha256"]}} for row in rows]
    for tool in TOOLS:
        folder = runs / tool
        provenance, entries = ledger(folder, tool, records)
        require(provenance["version"] == VERSIONS[tool], f"Unexpected converter version for {tool}")
        observations = []
        statuses = Counter()
        for identifier, entry in entries.items():
            artifact_pin, _ = artifact(folder, identifier, entry)
            epub, binding = bind_output(folder, identifier, artifact_pin)
            outcome = {"artifact": binding}
            statuses[binding["status"]] += 1
            if epub is not None:
                observation = assess(epub, references[identifier]["math"], meaning_diagnostics=meaning_diagnostics)
                bind_output(folder, identifier, artifact_pin)
                outcome.update(observation)
                observations.append(observation)
            documents[identifier]["tools"][tool] = outcome
        tools[tool] = {**provenance, **summarize(observations),
                       "document_statuses": statuses, "scored_documents": len(observations)}
        if meaning_diagnostics:
            tools[tool]["meaning"] = Counter(row["status"] for item in observations for row in item["meaning"].values())
    return {"version": 1, "official": False, "comparison_revision": SCORER_REVISION,
            "scoring_code_sha256": scoring_code(),
            "selection_sha256": SELECTION_PIN, "expected_per_tool": expected,
            "documents": documents, "tools": tools}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=lambda path: Path(path).resolve(), required=True)
    parser.add_argument("--selection", type=Path, default=SELECTION)
    subcommands = parser.add_subparsers(dest="action", required=True)
    subcommands.add_parser("fetch", help="Download only the pinned PDF and XML files")
    convert_parser = subcommands.add_parser("convert", help="Run the pinned converter versions")
    score_parser = subcommands.add_parser("score", help="Score the bound local converter artifacts")
    for command in (convert_parser, score_parser):
        command.add_argument("--runs", type=lambda path: Path(path).resolve(), required=True)
    for name in ("calibre", "vermicell-repo"):
        convert_parser.add_argument(f"--{name}", type=lambda path: Path(path).resolve(), required=True)
    score_parser.add_argument("--out", type=Path, required=True)
    score_parser.add_argument("--meaning-diagnostics", action="store_true")
    args = parser.parse_args()
    rows = read_selection(args.selection)
    if args.action == "convert":
        convert(args, rows)
    else:
        references = load_references(args.root, rows, download=args.action == "fetch")
        if args.action == "score":
            report = score(args.runs, rows, references, meaning_diagnostics=args.meaning_diagnostics)
            load_references(args.root, rows)
            write_new(args.out, report)


if __name__ == "__main__":
    main()
