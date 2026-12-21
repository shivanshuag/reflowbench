"""Run paired source-evidence diagnostics on existing local EPUBs."""

import argparse
from collections import Counter
import importlib.util
import json
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from reflowbench import equations, structure_check
from reflowbench.editorial import digest, unique_fields
from reflowbench.math_evidence import build_evidence


def load_structure_extractor():
    source = Path(__file__).with_name("jats_structure.py")
    spec = importlib.util.spec_from_file_location("jats_structure", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.structure


def decode(data):
    return json.loads(data, object_pairs_hook=unique_fields)


def load_pairs(math_dir, structure_dir, manifest_data, jats_dir=None):
    manifest = {}
    for row in decode(manifest_data)["drafts"]:
        identifier = row["candidate_id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", identifier) or identifier in manifest:
            raise ValueError(f"Invalid or repeated candidate ID: {identifier}")
        for key in ("pdf_sha256", "jats_sha256"):
            if not re.fullmatch(r"[0-9a-f]{64}", row[key]):
                raise ValueError(f"{identifier}: invalid manifest {key}")
        manifest[identifier] = row

    math_ids = {path.stem for path in math_dir.glob("*.json")}
    structure_ids = {path.stem for path in structure_dir.glob("*.json")}
    if not math_ids or math_ids != structure_ids or not math_ids <= manifest.keys():
        raise ValueError("Math and structure input sets must match and occur in the pilot manifest")
    extract_structure = load_structure_extractor() if jats_dir is not None else None
    pairs = {}
    for identifier in sorted(math_ids):
        pinned = manifest[identifier]
        math_data = (math_dir / f"{identifier}.json").read_bytes()
        structure_data = (structure_dir / f"{identifier}.json").read_bytes()
        math, structural = decode(math_data), decode(structure_data)
        if math.get("candidate_id") != identifier or math.get("jats_sha256") != pinned["jats_sha256"]:
            raise ValueError(f"{identifier}: math evidence ID or JATS pin mismatch")
        for key in ("candidate_id", "jats_sha256", "pdf_sha256"):
            if key in structural and structural[key] != pinned[key]:
                raise ValueError(f"{identifier}: structure evidence {key} mismatch")
        if "pdf_sha256" in math and math["pdf_sha256"] != pinned["pdf_sha256"]:
            raise ValueError(f"{identifier}: math evidence PDF pin mismatch")
        for key in ("sections", "figures", "tables", "xrefs"):
            if not isinstance(structural.get(key), list):
                raise ValueError(f"{identifier}: invalid structure evidence field {key}")
        if jats_dir is not None:
            jats = (jats_dir / f"{identifier}.xml").read_bytes()
            if build_evidence(jats, pinned)[0] != math or extract_structure(jats) != structural:
                raise ValueError(f"{identifier}: evidence differs from pinned JATS regeneration")
        metadata = {
            "id": identifier, "jats_sha256": pinned["jats_sha256"],
            "pdf_sha256": pinned["pdf_sha256"], "jats_regenerated": jats_dir is not None,
            "math_evidence_sha256": digest(math_data),
            "structure_evidence_sha256": digest(structure_data),
        }
        pairs[identifier] = (metadata, math, structural)
    return pairs


def inspect_outputs(directory, pairs):
    log = directory / "run.jsonl"
    records = {}
    if log.is_file():
        for line in log.read_bytes().splitlines():
            if not line.strip():
                continue
            row = decode(line)
            identifier = row.get("id")
            if identifier in pairs:
                if identifier in records:
                    raise ValueError(f"{identifier}: repeated output log record")
                records[identifier] = row
    outcomes = []
    for identifier, (metadata, math, structural) in pairs.items():
        output = dict(metadata)
        outcomes.append(output)
        path = directory / f"{identifier}.epub"
        refusal = directory / f"{identifier}.refusal.json"
        record = records.get(identifier, {})
        try:
            if record.get("source_sha256") not in (None, metadata["pdf_sha256"]):
                raise ValueError("Output log PDF input pin mismatch")
            if refusal.is_file() and path.is_file():
                raise ValueError("Conflicting EPUB and refusal artifacts")
            if not path.is_file():
                if refusal.is_file():
                    output.update(status="refused", refusal_sha256=digest(refusal.read_bytes()))
                elif record.get("status") not in (None, "emitted"):
                    output.update(status="failed-output", logged_status=record["status"])
                else:
                    output.update(status="missing-epub")
                continue
            epub_pin = digest(path.read_bytes())
            if (record.get("output_sha256") not in (None, epub_pin)
                    or record.get("status") not in (None, "emitted")):
                raise ValueError("EPUB conflicts with output log")
            output["epub_sha256"] = epub_pin
            output["epub_pin_verified"] = record.get("output_sha256") == epub_pin
            output["math"] = equations.evaluate(path, math)
            output["structure"] = structure_check.evaluate(path, structural)
            if any(detail.get("check") == "epub" and detail["status"] == "review"
                   for detail in output["structure"]["details"]):
                raise ValueError("Structure evaluator could not read EPUB")
            output["status"] = "diagnosed"
        except (OSError, BadZipFile, ParseError, KeyError, AttributeError, TypeError, ValueError) as exc:
            output.update(status="failed-output", error=str(exc))
    return outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--math-dir", required=True, type=Path)
    parser.add_argument("--structure-dir", required=True, type=Path)
    parser.add_argument("--epub-dir", required=True, action="append", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--manifest", type=Path, default=Path("docs/source-draft-pilot.json"))
    parser.add_argument("--jats-dir", type=Path, help="Regenerate evidence from pinned local JATS")
    args = parser.parse_args()
    try:
        manifest_data = args.manifest.read_bytes()
        pairs = load_pairs(args.math_dir, args.structure_dir, manifest_data, args.jats_dir)
        attempts = [{"directory": str(directory), "outputs": inspect_outputs(directory, pairs)}
                    for directory in args.epub_dir]
        report = {"status": "unreviewed diagnostics", "manifest_sha256": digest(manifest_data),
                  "output_counts": dict(Counter(output["status"] for attempt in attempts
                                                for output in attempt["outputs"])),
                  "attempts": attempts}
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out / "paper-checks.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, TypeError, KeyError, ParseError) as exc:
        parser.exit(2, f"Paper checks failed: {exc}\n")


if __name__ == "__main__":
    main()
