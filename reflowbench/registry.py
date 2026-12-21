"""Validate corpus manifests and prepare paired scoring inputs."""

import argparse
from collections import Counter
from collections.abc import Iterator
from hashlib import file_digest
import json
import os
from pathlib import Path
import tempfile

from jsonschema import Draft202012Validator


SCHEMAS = Path(__file__).resolve().parent / "schemas"
REDISTRIBUTABLE_LICENCES = frozenset({
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "CC0-1.0",
    "CC-BY-3.0",
    "CC-BY-4.0",
    "CC-BY-SA-3.0",
    "CC-BY-SA-4.0",
    "MIT",
    "Unlicense",
    "Public-Domain",
})


def _validator() -> Draft202012Validator:
    truth = json.loads((SCHEMAS / "truth.schema.json").read_text(encoding="utf-8"))
    corpus = json.loads((SCHEMAS / "corpus.schema.json").read_text(encoding="utf-8"))
    corpus["$defs"].update(truth.pop("$defs"))
    corpus["properties"]["truth"] = truth
    return Draft202012Validator(corpus)


def _unique_keys(pairs: list[tuple]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON field {key!r}")
        obj[key] = value
    return obj


def _read_rows(manifest: Path) -> Iterator[tuple[int, dict]]:
    with manifest.open(encoding="utf-8") as stream:
        for lineno, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                yield lineno, json.loads(line, object_pairs_hook=_unique_keys)
            except ValueError as error:
                raise ValueError(f"{manifest}:{lineno}: {error}") from error


def _corpus_file(manifest: Path, value: str, suffix: str) -> Path:
    root = manifest.resolve().parent
    relative = Path(value)
    path = (root / relative).resolve()
    if relative.is_absolute() or not path.is_relative_to(root):
        raise ValueError(f"path must stay within the corpus directory: {value!r}")
    if path.suffix.lower() != suffix or not path.is_file():
        raise ValueError(f"expected an existing {suffix} file: {value!r}")
    return path


def load_manifest(manifest: Path) -> list[dict]:
    """Read JSONL rows, checking annotations, local inputs and source checksums."""
    validator = _validator()
    rows = []
    seen = set()
    for lineno, row in _read_rows(manifest):
        try:
            error = next(validator.iter_errors(row), None)
            if error:
                raise ValueError(f"{error.json_path}: {error.message}")
            if row["id"] in seen:
                raise ValueError(f"duplicate corpus ID {row['id']!r}")
            seen.add(row["id"])
            if row["licence"] not in REDISTRIBUTABLE_LICENCES:
                raise ValueError(f"unrecognized redistribution licence {row['licence']!r}")
            if row["tier"] != "synthetic" and "provenance" not in row:
                raise ValueError("external documents require a provenance URL")
            tags = {tag.lower() for tag in row["languages"]}
            if len(tags) != len(row["languages"]):
                raise ValueError("language tags must be unique regardless of case")
            primary_languages = {tag.split("-", 1)[0] for tag in tags}
            if row["multilingual"] != (len(primary_languages) > 1):
                raise ValueError("multilingual must match the number of primary language subtags")

            source = _corpus_file(manifest, row["source"], ".pdf")
            with source.open("rb") as stream:
                checksum = file_digest(stream, "sha256").hexdigest()
            if row["sha256"] != checksum:
                raise ValueError(f"SHA-256 mismatch for {row['source']!r}")
            reference = _corpus_file(manifest, row["reference"], ".txt")
            if not reference.read_text(encoding="utf-8").strip():
                raise ValueError(f"empty reference text: {row['reference']!r}")
        except (OSError, ValueError) as error:
            raise ValueError(f"{manifest}:{lineno}: {error}") from error
        rows.append(row)

    if not rows:
        raise ValueError(f"{manifest}: corpus manifest has no rows")
    return rows


def _counts(rows: list[dict]) -> dict:
    return {
        "documents": len(rows),
        "languages": dict(Counter(tag.lower() for row in rows for tag in row["languages"])),
        "scripts": dict(Counter(tag for row in rows for tag in row["scripts"])),
        "directions": dict(Counter(row["direction"] for row in rows)),
        "types": dict(Counter(row["type"] for row in rows)),
        "tiers": dict(Counter(row["tier"] for row in rows)),
    }


def coverage(rows: list[dict]) -> dict:
    """Count documents per annotation across the corpus and multilingual subset."""
    return {
        "all": _counts(rows),
        "multilingual": _counts([row for row in rows if row["multilingual"]]),
    }


def _read_outcome(directory: Path, doc_id: str, relative_to: Path) -> tuple[str | None, dict | None]:
    epub = directory / f"{doc_id}.epub"
    refusal = directory / f"{doc_id}.refusal.json"
    if epub.exists() and refusal.exists():
        raise ValueError(f"{directory}: both EPUB and refusal exist for {doc_id!r}")
    if epub.is_file():
        return os.path.relpath(epub.resolve(), relative_to), None
    if refusal.is_file():
        record = json.loads(refusal.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
        if (
            not isinstance(record, dict)
            or set(record) - {"code", "reason"}
            or not isinstance(record.get("code"), str)
            or not record["code"].strip()
            or ("reason" in record and not isinstance(record["reason"], str))
        ):
            raise ValueError(f"{refusal}: expected a nonblank code and an optional string reason")
        return None, record
    raise ValueError(f"{directory}: missing EPUB or explicit refusal for {doc_id!r}")


def write_pairs(manifest: Path, before_dir: Path, after_dir: Path, output: Path) -> None:
    """Create a portable pairing manifest once both runs have complete outcomes."""
    rows = load_manifest(manifest)
    relative_to = output.resolve().parent
    outcomes = []
    for row in rows:
        pair = {
            key: row[key]
            for key in ("id", "languages", "scripts", "direction", "type", "tier", "multilingual")
        }
        pair["group"] = row.get("group", row["type"])
        reference = _corpus_file(manifest, row["reference"], ".txt")
        pair["reference"] = os.path.relpath(reference, relative_to)
        if "truth" in row:
            pair["truth"] = row["truth"]
        for side, directory in (("before", before_dir), ("after", after_dir)):
            path, refusal = _read_outcome(directory, row["id"], relative_to)
            pair[side] = path
            if refusal is not None:
                pair[f"{side}_refusal"] = refusal
        outcomes.append(pair)

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=output.parent, delete=False
    ) as stream:
        temporary = Path(stream.name)
        try:
            for pair in outcomes:
                stream.write(json.dumps(pair, ensure_ascii=False, sort_keys=True) + "\n")
            stream.close()
            temporary.replace(output)
        finally:
            temporary.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate inputs and print corpus coverage")
    validate.add_argument("manifest", type=Path)
    pair = commands.add_parser("pair", help="write paired comparison inputs")
    pair.add_argument("manifest", type=Path)
    pair.add_argument("before_dir", type=Path)
    pair.add_argument("after_dir", type=Path)
    pair.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            print(json.dumps(coverage(load_manifest(args.manifest)), indent=2, sort_keys=True))
        else:
            write_pairs(args.manifest, args.before_dir, args.after_dir, args.out)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
