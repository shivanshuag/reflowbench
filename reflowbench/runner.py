"""Run a trusted local converter once per corpus item."""

import argparse
from hashlib import file_digest
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from .epub import read_epub
from .registry import load_manifest


def _execute(argv: list[str], cwd: Path, timeout: float) -> int:
    with subprocess.Popen(
        argv, cwd=cwd, stdin=subprocess.DEVNULL, start_new_session=True
    ) as process:
        try:
            return process.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise


def _convert(
    command: list[str],
    source: Path,
    destination: Path,
    refusal: Path,
    timeout: float,
    refusal_code: int | None,
) -> dict:
    with TemporaryDirectory(prefix=".item-", dir=destination.parent) as directory:
        workdir = Path(directory)
        candidate = workdir / "output.epub"
        placeholders = {"{input}": str(source), "{output}": str(candidate)}
        argv = [re.sub(r"\{(?:input|output)\}", lambda m: placeholders[m[0]], arg) for arg in command]
        try:
            returncode = _execute(argv, workdir, timeout)
        except subprocess.TimeoutExpired:
            return {"status": "timeout", "error": "converter timed out"}
        except OSError as error:
            return {"status": "error", "error": f"could not start converter: {error}"}

        result = {"exit_code": returncode}
        if returncode == refusal_code:
            if candidate.exists() or candidate.is_symlink():
                return result | {"status": "error", "error": "converter refused and left output"}
            record = {"code": "converter-refused", "reason": f"Converter exited with code {returncode}."}
            marker = workdir / "refusal.json"
            marker.write_text(json.dumps(record) + "\n", encoding="utf-8")
            marker.replace(refusal)
            return result | {"status": "refused", "refusal": record}
        if returncode != 0:
            return result | {"status": "error", "error": "converter exited unsuccessfully"}
        if candidate.is_symlink() or not candidate.is_file():
            return result | {"status": "error", "error": "converter did not produce a regular EPUB file"}

        try:
            read_epub(candidate)
            with candidate.open("rb") as stream:
                checksum = file_digest(stream, "sha256").hexdigest()
        except (AttributeError, BadZipFile, KeyError, OSError, ParseError, RuntimeError, ValueError) as error:
            return result | {"status": "error", "error": f"could not read converter EPUB: {error}"}
        candidate.replace(destination)
        return result | {"status": "emitted", "output_sha256": checksum}


def run(
    manifest: Path,
    output: Path,
    command: list[str],
    *,
    name: str,
    version: str,
    timeout: float = 120,
    refusal_code: int | None = None,
) -> bool:
    """Convert all items and return whether every item emitted or explicitly refused."""
    if os.name != "posix":
        raise ValueError("the runner requires POSIX process groups")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
        raise ValueError("--name must be a slug containing letters, numbers, dots, underscores or hyphens")
    if not version.strip():
        raise ValueError("--version must be nonblank")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("--timeout must be a positive finite number")
    if refusal_code is not None and not 1 <= refusal_code <= 255:
        raise ValueError("--refusal-code must be an exit code from 1 to 255")
    if not command or any(
        not any(placeholder in arg for arg in command[1:])
        for placeholder in ("{input}", "{output}")
    ):
        raise ValueError("converter arguments must include {input} and {output}")
    executable = shutil.which(command[0])
    if executable is None:
        raise ValueError(f"converter executable not found: {command[0]!r}")
    command = [os.path.abspath(executable), *command[1:]]
    rows = load_manifest(manifest)
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError(f"run directory must be empty: {output}")

    complete = True
    with (output / "run.jsonl").open("x", encoding="utf-8") as ledger:
        for row in rows:
            doc_id = row["id"]
            source = (manifest.resolve().parent / row["source"]).resolve()
            started = monotonic()
            try:
                result = _convert(
                    command, source,
                    output / f"{doc_id}.epub", output / f"{doc_id}.refusal.json",
                    timeout, refusal_code,
                )
            except OSError as error:
                result = {"status": "error", "error": f"run I/O failed: {error}"}
            entry = {
                "id": doc_id,
                "tool": {"name": name, "version": version},
                "source_sha256": row["sha256"],
                "elapsed_seconds": monotonic() - started,
                "output_sha256": None,
            } | result
            ledger.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
            ledger.flush()
            if result["status"] in {"timeout", "error"}:
                complete = False
                print(f"{doc_id}: {result['error']}", file=sys.stderr)
    return complete


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description=__doc__,
        usage="%(prog)s MANIFEST --out DIR --name NAME --version VERSION "
        "[--timeout SECONDS] [--refusal-code CODE] -- executable {input} {output}",
    )
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--refusal-code", type=int)
    separator = args.index("--") if "--" in args else len(args)
    options = parser.parse_args(args[:separator])
    try:
        complete = run(
            options.manifest, options.out, args[separator + 1:],
            name=options.name, version=options.version,
            timeout=options.timeout, refusal_code=options.refusal_code,
        )
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "conversion interrupted\n")
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
