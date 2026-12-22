"""Replay published scoring reports with original and restored DocLang references."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import copytree
import subprocess
import sys
from tempfile import TemporaryDirectory

# Independent pins from the published replay procedures.
READER_PIN = "bba183b4a68921d7012a4cb85c5d75a5af9d43d337bd8f25246e1e35d6022ede"
REVIEW_PIN = "e5bb8fece788fd9feebd8ef0b37474da0e07f8495f3b7a7a214f2dfac6e8485f"
SEMANTIC_PIN = "ddde5e2ccb31f78025de876a7b5e5934717669ce3bd0aad3e172e99fda0f02b4"
LAYER_PIN = "7004d1575fe53b4a000b98809c7c3d3f5a4fab24b83adce8d5c5e0aaf0f220ca"
FRESH_MATRIX_PIN = "1220789b24282bcd85e05596aa942a0cf5d3bdd504da864490df7b88cf6dace8"

REPLAYS = (
    ("reading5", "scripts.reading_pilot",
     ("replay", "--lock", "work/read5/reader.lock.json", "--lock-sha256", READER_PIN,
      "--output")),
    ("semantic5", "scripts.semantic_pilot",
     ("--exploratory", "--runs", "work/pilot50", "--freeze-sha256", SEMANTIC_PIN, "--out")),
    ("layer-content5", "reflowbench.layer_content", ("--freeze-sha256", LAYER_PIN, "--out")),
    ("layer-objects5", "reflowbench.layer_objects", ("--freeze-sha256", LAYER_PIN, "--out")),
    ("effective5", "scripts.effective_pilot", ("--matrix-sha256", FRESH_MATRIX_PIN, "--out")),
)


def link_entries(source, destination, excluded=()):
    destination.mkdir()
    for entry in source.iterdir():
        if entry.name not in excluded:
            (destination / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())


def copy_pinned(source, destination, pin):
    data = source.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError(f"Pinned replay input differs at {source}")
    with destination.open("xb") as stream:
        stream.write(data)
    return data


def stage(root, destination, references):
    destination.mkdir()
    (destination / "docs").symlink_to(root / "docs", target_is_directory=True)
    work = destination / "work"
    link_entries(root / "work", work, {"semantic5", "layers5", "read5", "recheck5"})
    for name in ("semantic5", "layers5"):
        source = references / name
        if not source.is_dir():
            raise ValueError(f"Expected replay directory at {source}")
        (work / name).symlink_to(source, target_is_directory=True)

    recheck = work / "recheck5"
    reference = references / "recheck5"
    link_entries(root / "work/recheck5", recheck, {"decision", "effective", "lock.json"})
    lock = json.loads(copy_pinned(reference / "lock.json", recheck / "lock.json", REVIEW_PIN))
    decisions = {
        path.name: pin for name, pin in lock["inputs"].items()
        if (path := Path(name)).parent == Path("work/recheck5/decision")
        and path.suffix in (".json", ".md")
    }
    link_entries(root / "work/recheck5/decision", recheck / "decision", decisions)
    for name, pin in decisions.items():
        copy_pinned(reference / "decision" / name, recheck / "decision" / name, pin)

    # The effective scorer may write rebuilt graphs. Stage the pinned files in a fresh directory.
    effective = recheck / "effective"
    effective.mkdir()
    graph_pins = {f"{document}.json": pin for document, pin in lock["effective_sha256"].items()}
    if {path.name for path in (reference / "effective").glob("*.json")} != graph_pins.keys():
        raise ValueError(f"Effective graph inventory differs at {reference / 'effective'}")
    for name, pin in graph_pins.items():
        copy_pinned(reference / "effective" / name, effective / name, pin)

    reader = work / "read5"
    reference = references / "read5"
    reader_lock = (reference / "reader.lock.json").read_bytes()
    if sha256(reader_lock).hexdigest() != READER_PIN:
        raise ValueError(f"Pinned replay input differs at {reference / 'reader.lock.json'}")
    lock = json.loads(reader_lock)
    reader_inputs = {Path(name).relative_to("work/read5"): pin
                     for name, pin in lock["task_files_sha256"].items()}
    reader_inputs[Path("paper/flow-breaks.json")] = lock["flow_break_review"]["sha256"]
    reader_source = root / "work/read5"
    excluded = {Path("reader.lock.json"), *reader_inputs}

    def ignore_reader_inputs(directory, names):
        relative = Path(directory).relative_to(reader_source)
        return {name for name in names if relative / name in excluded}

    # The reading scorer requires the supporting evidence to resolve beneath its reader tree.
    copytree(reader_source, reader, ignore=ignore_reader_inputs)
    with (reader / "reader.lock.json").open("xb") as stream:
        stream.write(reader_lock)
    for name, pin in reader_inputs.items():
        (reader / name).parent.mkdir(parents=True, exist_ok=True)
        copy_pinned(reference / name, reader / name, pin)


def run(root, restored_root):
    if restored_root.resolve() == (root / "work").resolve():
        raise ValueError("Restored references must be staged separately from the original work tree")
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    source = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (source, env.get("PYTHONPATH"))))
    with TemporaryDirectory(prefix="doclang-parity-") as temporary:
        scratch = Path(temporary)
        for label, references in (("original", root / "work"), ("restored", restored_root)):
            checkout = scratch / label
            stage(root, checkout, references)
            for name, module, args in REPLAYS:
                output = checkout / f"{name}.json"
                subprocess.run(
                    [sys.executable, "-m", module, *args, str(output)],
                    cwd=checkout, env=env, check=True,
                )
                replayed = output.read_bytes()
                published = (root / "docs" / output.name).read_bytes()
                if replayed != published:
                    raise ValueError(f"{label} {name} replay differs from the published report")
                print(f"{label} {name} matches the published report", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--restored-root", type=Path, required=True,
                        help="Directory containing the restored semantic5, layers5, recheck5 and read5 trees")
    args = parser.parse_args()
    try:
        run(args.root.resolve(), args.restored_root.resolve())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"DocLang parity failed: {error}\n")


if __name__ == "__main__":
    main()
