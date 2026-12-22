"""Run the pinned converters on the prospective 20-document cohort."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

import pymupdf

from scripts.fresh_run import VERSIONS, run_engine, sha256
from scripts.prospective20 import SELECTION_PIN, TOOLS
from scripts.reviewed_comparison import digest, read_json, require


def conversion_rows(selection, pdfs, sources):
    data = selection.read_bytes()
    require(digest(data) == SELECTION_PIN, "Prospective selection SHA-256 differs")
    rows = []
    for document in read_json(data)["documents"]:
        identifier = document["id"]
        pdf = pdfs / f"{identifier}.pdf"
        suffix = "html" if identifier.startswith("sbc-") else "xml"
        source = sources / f"{identifier}.{suffix}"
        require(sha256(pdf) == document["pdf_sha256"], f"Pinned PDF differs for {identifier}")
        require(sha256(source) == document["source_sha256"], f"Pinned publisher source differs for {identifier}")
        rows.append({"id": identifier, "source_sha256": {"pdf": document["pdf_sha256"]}})
    return rows


def converter_commands(calibre, vermicell_repo):
    git = ["git", "-C", str(vermicell_repo)]
    revision = subprocess.check_output([*git, "rev-parse", "--short=7", "HEAD"], text=True).strip()
    dirty = subprocess.check_output([*git, "status", "--porcelain"], text=True)
    require(revision == VERSIONS["vermicell"] and not dirty,
            f"Expected a clean Vermicell checkout at {VERSIONS['vermicell']}")
    require(pymupdf.__version__ == VERSIONS["pymupdf"], f"Expected PyMuPDF {VERSIONS['pymupdf']}")
    version = subprocess.check_output([str(calibre), "--version"], text=True).splitlines()
    require(version and version[0] == f"ebook-convert (calibre {VERSIONS['calibre']})",
            f"Expected Calibre {VERSIONS['calibre']}")
    cli = vermicell_repo / "packages/pdf-to-epub/scripts/convert.mts"
    require(cli.is_file(), "Vermicell converter entry point is missing")
    return {
        "calibre": [str(calibre), "{input}", "{output}"],
        "vermicell": ["node", "--conditions=vermicell-source", str(cli),
                      "{input}", "{output}", "{report}"],
        "pymupdf": [sys.executable, "-m", "scripts.local_tools", "pymupdf", "{input}", "{output}"],
    }


def run(args):
    rows = conversion_rows(args.selection, args.pdfs, args.sources)
    commands = converter_commands(args.calibre, args.vermicell_repo)
    args.output.mkdir(parents=True, exist_ok=True)
    for tool in TOOLS:
        folder = args.output / tool
        require(not folder.exists() and not folder.is_symlink(), f"Converter output already exists for {tool}")
    with ThreadPoolExecutor(max_workers=len(TOOLS)) as pool:
        jobs = [pool.submit(run_engine, tool, commands[tool], args.output, args.pdfs, rows) for tool in TOOLS]
        for job in jobs:
            job.result()
    conversion_rows(args.selection, args.pdfs, args.sources)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("selection", "pdfs", "sources", "output", "calibre", "vermicell-repo"):
        parser.add_argument(f"--{name}", required=True, type=lambda path: Path(path).resolve())
    run(parser.parse_args())


if __name__ == "__main__":
    main()
