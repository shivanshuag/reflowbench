"""Rerun the three semantic-pilot tools and pin the resulting artifacts."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
import json
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic

import pymupdf

from reflowbench.runner import _convert
from scripts.matrix_run import artifact
from scripts.reviewed_comparison import output, write_new
from scripts.semantic_pilot import bind_output

VERSIONS = {"calibre": "9.18.0", "vermicell": "1053a24", "pymupdf": "2.3"}


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def run_engine(engine, command, root, sources, rows, *, continue_on_failure=False):
    folder = root / engine
    folder.mkdir()
    artifacts = {}
    with (folder / "run.jsonl").open("x", encoding="utf-8") as ledger:
        for row in rows:
            identifier = row["id"]
            log = folder / f"{identifier}.log"
            epub = folder / f"{identifier}.epub"
            refusal = folder / f"{identifier}.refusal.json"
            argv = [arg.replace("{report}", str(folder / f"{identifier}.report.json"))
                    for arg in command]
            started = monotonic()
            result = _convert(
                ["bash", "-c", 'log=$1; shift; exec "$@" >"$log" 2>&1', "log-converter",
                 str(log), *argv],
                sources / f"{identifier}.pdf", epub, refusal, 240,
                2 if engine == "vermicell" else None,
            )
            if result["status"] == "refused":
                refusal.unlink()
                _, pin = output(folder, identifier)
                result |= pin
            elif result["status"] in {"error", "timeout"} and continue_on_failure:
                # Preserve any failed native report without treating it as a refusal.
                native_report = folder / f"{identifier}.report.json"
                if native_report.exists():
                    native_report.rename(folder / f"{identifier}.failed-report.json")
                if log.is_file():
                    result["log_sha256"] = sha256(log)
            entry = {
                "id": identifier, "tool": {"name": engine, "version": VERSIONS[engine]},
                "source_sha256": row["source_sha256"]["pdf"], "reused": False,
                "elapsed_seconds": monotonic() - started, "output_sha256": None,
            } | result
            ledger.write(json.dumps(entry, sort_keys=True) + "\n")
            ledger.flush()
            if result["status"] not in {"emitted", "refused"}:
                if not continue_on_failure:
                    raise RuntimeError(f"{engine}/{identifier} failed. See the local ledger.")
                artifact(folder, identifier, entry)
                continue
            pin, _ = artifact(folder, identifier, entry)
            bind_output(folder, identifier, pin)
            artifacts[identifier] = {"artifact": pin}
    return engine, artifacts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("pdfs", "ids", "baseline", "output", "calibre", "vermicell-repo"):
        parser.add_argument(f"--{name}", required=True, type=lambda path: Path(path).resolve())
    args = parser.parse_args()
    baseline = json.loads(args.baseline.read_bytes())
    indexed = {row["id"]: row for row in baseline["documents"]}
    ids = args.ids.read_text().splitlines()
    if len(ids) != 5 or len(set(ids)) != 5 or any(
        not re.fullmatch(r"[a-z0-9][a-z0-9-]*", identifier) for identifier in ids
    ):
        raise ValueError("Expected five distinct document IDs")
    rows = [{"id": identifier, "source_sha256": indexed[identifier]["source_sha256"]}
            for identifier in ids]
    for row in rows:
        if sha256(args.pdfs / f"{row['id']}.pdf") != row["source_sha256"]["pdf"]:
            raise ValueError(f"Source hash differs for {row['id']}")
    git = ["git", "-C", str(args.vermicell_repo)]
    revision = subprocess.check_output([*git, "rev-parse", "--short=7", "HEAD"], text=True).strip()
    dirty = subprocess.check_output([*git, "status", "--porcelain"], text=True)
    version = subprocess.check_output([args.calibre, "--version"], text=True).splitlines()[0]
    if (revision != VERSIONS["vermicell"] or dirty or
        version != f"ebook-convert (calibre {VERSIONS['calibre']})" or
        pymupdf.__version__ != VERSIONS["pymupdf"]):
        raise ValueError("Converter versions or Vermicell checkout differ from baseline")
    cli = args.vermicell_repo / "packages/pdf-to-epub/scripts/convert.mts"
    commands = {
        "calibre": [str(args.calibre), "{input}", "{output}"],
        "vermicell": ["node", "--conditions=vermicell-source", str(cli),
                      "{input}", "{output}", "{report}"],
        "pymupdf": [sys.executable, "-m", "scripts.local_tools", "pymupdf", "{input}", "{output}"],
    }
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        raise ValueError("Output directory must be empty")
    with ThreadPoolExecutor(max_workers=len(commands)) as pool:
        futures = [pool.submit(run_engine, engine, command, args.output, args.pdfs, rows)
                   for engine, command in commands.items()]
        artifacts = dict(future.result() for future in futures)
    for row in rows:
        if sha256(args.pdfs / f"{row['id']}.pdf") != row["source_sha256"]["pdf"]:
            raise ValueError(f"Source changed during run for {row['id']}")
        row["tools"] = {engine: pins[row["id"]] for engine, pins in artifacts.items()}
    write_new(args.output / "matrix.json", {
        "version": 1, "official": False, "document_count": len(rows), "documents": rows,
        "tools": {engine: {"version": VERSIONS[engine],
                            "ledger_sha256": sha256(args.output / engine / "run.jsonl")}
                  for engine in commands},
        "freeze_sha256": baseline["freeze_sha256"],
    })


if __name__ == "__main__":
    main()
