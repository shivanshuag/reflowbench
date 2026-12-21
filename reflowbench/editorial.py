"""Compare two EPUB outputs against a source-anchored editorial plan."""

import argparse
import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from zipfile import BadZipFile

from jsonschema import Draft202012Validator

from .compare import markdown_text
from .epub import _label, read_epub
from .metrics import score

REQUIRED = {"retain", "relocate"}
REVIEW = {"visual", "needs-review"}
SCHEMA = Draft202012Validator(json.loads(
    (Path(__file__).parent / "schemas" / "editorial.schema.json").read_text(encoding="utf-8")
))


def validate_schema(plan):
    error = next(SCHEMA.iter_errors(plan), None)
    if error is not None:
        location = ".".join(map(str, error.absolute_path)) or "plan"
        raise ValueError(f"Invalid editorial schema at {location}: {error.message}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique_fields(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def pdf_page_count(plan, pdf):
    expected = plan.get("pdf_sha256")
    if expected is None and pdf is None:
        return None
    if expected is None or pdf is None:
        raise ValueError("Supply --pdf together with a PDF-bound plan")
    if digest(pdf) != expected:
        raise ValueError("Editorial plan PDF SHA-256 does not match PDF bytes")
    try:
        import pymupdf
    except ImportError as exc:
        raise ValueError("PDF binding requires the review extra") from exc
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        if not document.is_pdf or document.needs_pass or document.is_repaired or document.page_count < 1:
            raise ValueError("PDF binding requires a readable, unrepaired PDF with pages")
        return document.page_count


def load_plan(source, plan, pdf=None):
    """Validate an exact partition and construct a converter-independent target."""
    validate_schema(plan)
    if type(plan["version"]) is not int:
        raise ValueError("Expected integer editorial plan version")
    if plan["source_sha256"] != digest(source):
        raise ValueError("Editorial plan source SHA-256 does not match reference bytes")
    pages = pdf_page_count(plan, pdf)
    tier = plan["tier"]
    if not isinstance(tier, str) or not tier.strip():
        raise ValueError("Expected a nonblank reference tier")
    reference = source.decode("utf-8")
    if reference.startswith("\ufeff"):
        raise ValueError("Expected UTF-8 reference without a byte order mark")
    entries = plan["elements"]
    cursor = 0
    by_id = {}
    retained = []
    moved = defaultdict(list)
    for entry in entries:
        identifier = entry.get("id")
        if (not isinstance(identifier, str) or not identifier.strip()
                or not identifier.isprintable() or identifier in by_id):
            raise ValueError("Expected unique, printable, nonblank element IDs")
        start, end = entry.get("start"), entry.get("end")
        if type(start) is not int or type(end) is not int or not start == cursor < end <= len(reference):
            raise ValueError(f"{identifier}: expected a contiguous span at offset {cursor}")
        if start and not (reference[start - 1].isspace() or reference[start].isspace()):
            raise ValueError(f"{identifier}: partition boundaries must touch whitespace")
        if pages is not None:
            page = entry["page"]
            x0, y0, x1, y1 = entry["bbox"]
            if type(page) is not int or not 1 <= page <= pages:
                raise ValueError(f"{identifier}: page must be an integer between 1 and {pages}")
            if not (all(math.isfinite(value) for value in entry["bbox"])
                    and 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                raise ValueError(f"{identifier}: expected a positive-area normalized bbox")
        disposition = entry.get("disposition")
        if disposition == "relocate":
            moved[entry["after"]].append(identifier)
        elif disposition == "retain":
            retained.append(identifier)
        elif disposition in REVIEW | {"exclude"} and not entry["reason"].strip():
            raise ValueError(f"{identifier}: expected a nonblank reason")
        phrase = _label(reference[start:end])
        if not phrase:
            raise ValueError(f"{identifier}: span has no text")
        by_id[identifier] = {**entry, "source_text": reference[start:end], "phrase": phrase}
        cursor = end
    if cursor != len(reference):
        raise ValueError("Editorial partition does not cover the end of the reference")
    if set(moved) - {None, *retained}:
        raise ValueError("Relocations must reference retained elements or null")
    order = [*moved[None]]
    for identifier in retained:
        order.extend([identifier, *moved[identifier]])
    if not order:
        raise ValueError("Editorial plan has no intended selectable text")
    return reference, by_id, order


def locate(text, elements, order):
    """Assign only nonoverlapping, distinguishable exact phrase occurrences."""
    groups = defaultdict(list)
    for key, element in elements.items():
        if element["disposition"] not in REVIEW:
            groups[element["phrase"]].append(key)
    states = {key: {"status": "review", "observed_spans": []} for key in elements}
    matches = []
    for phrase, keys in groups.items():
        # Positive lookahead exposes overlaps (including self-overlaps).
        left = r"(?<!\w)" if re.match(r"\w", phrase) else ""
        right = r"(?!\w)" if re.search(r"\w$", phrase) else ""
        pattern = left + "(?=" + re.escape(phrase) + right + ")"
        spans = [(m.start(), m.start() + len(phrase)) for m in re.finditer(pattern, text)]
        required = [key for key in keys if elements[key]["disposition"] in REQUIRED]
        excluded = [key for key in keys if key not in required]
        for key in required:
            states[key] = {"status": "missing", "observed_spans": spans}
        for key in excluded:
            states[key] = {"status": "absent", "observed_spans": spans}
        if not spans:
            continue
        if required and excluded or required and len(required) != len(spans) and (
                len(required) > 1 or len(spans) > 1):
            for key in keys:
                states[key]["status"] = "ambiguous"
        elif required:
            for key, span in zip(sorted(required, key=order.index), spans, strict=True):
                states[key] = {"status": "present", "observed_spans": [span]}
        else:
            for key in keys:
                states[key]["status"] = "leaked" if len(keys) == 1 else "ambiguous"
        matches.extend((start, end, phrase) for start, end in spans)
    longest = None
    for hit in sorted(matches):
        start, end, phrase = hit
        if longest and start < longest[1]:
            for key in groups[phrase] + groups[longest[2]]:
                states[key]["status"] = "ambiguous"
        if longest is None or end > longest[1]:
            longest = hit

    present = [(key, states[key]["observed_spans"][0][0]) for key in order
               if states[key]["status"] == "present"]
    for sequence, direction in ((present, 1), (reversed(present), -1)):
        furthest = None
        for key, offset in sequence:
            position = offset * direction
            if furthest is not None and position < furthest:
                states[key]["status"] = "misordered"
            furthest = position if furthest is None else max(furthest, position)

    # Unexplained text can include edited remnants of exclusions. Never certify it.
    cursor = 0
    unexplained = []
    for start, end in sorted(states[key]["observed_spans"][0] for key in order
                             if states[key]["status"] in {"present", "misordered"}):
        if text[cursor:start].strip():
            unexplained.append([cursor, start])
        cursor = end
    if text[cursor:].strip():
        unexplained.append([cursor, len(text)])
    return states, unexplained


def evaluate(source, plan, baseline, candidate, *, pdf=None):
    reference, elements, order = load_plan(source, plan, pdf)
    target = " ".join(elements[key]["phrase"] for key in order)
    report = {
        "version": 1, "source_sha256": digest(source), "tier": plan["tier"],
        "tier_status": "unverified declaration",
        "source_binding": "pdf-bound" if pdf is not None else "unbound text-only",
        "pdf_sha256": plan.get("pdf_sha256"),
        "target": target, "target_order": order, "elements": elements,
    }
    if plan["tier"] == "model-draft":
        report["tier_note"] = "Scores measure agreement with a model-draft transcription."
    for name, path in (("baseline", baseline), ("candidate", candidate)):
        actual = read_epub(path)["text"] if path is not None else ""
        text = _label(actual)
        states, unexplained = locate(text, elements, order)
        report[name] = {
            "refused": path is None,
            "epub_sha256": digest(path.read_bytes()) if path is not None else None,
            "raw_metrics": score(reference, actual),
            "editorial_metrics": score(target, text),
            "normalized_text": text,
            "elements": states,
            "leaked_exclusions": [key for key, state in states.items() if state["status"] == "leaked"],
            "unexplained_spans": unexplained,
        }
    a, b = report["baseline"], report["candidate"]
    regressions = []
    if not a["refused"] and b["refused"]:
        regressions.append({"reason": "candidate refused"})
    for key, state in b["elements"].items():
        old, new = a["elements"][key]["status"], state["status"]
        if old == "present" and new in {"missing", "misordered"}:
            regressions.append({"element": key, "reason": new})
        if old == "absent" and new == "leaked":
            regressions.append({"element": key, "reason": "new exclusion leakage"})
    a_metrics, b_metrics = a["editorial_metrics"], b["editorial_metrics"]
    if (not a_metrics["bounded"] and not b_metrics["bounded"]
            and b_metrics["edits"] > a_metrics["edits"]):
        regressions.append({"reason": "more editorial character edits"})
    report["regressions"] = regressions
    uncertain = (
        a["refused"] or b["refused"] or a_metrics["bounded"] or b_metrics["bounded"]
        or bool(b["unexplained_spans"])
        or any(state["status"] != ("present" if elements[key]["disposition"] in REQUIRED else "absent")
               for key, state in b["elements"].items())
        or any(state["status"] in {"ambiguous", "review"} for side in (a, b)
               for state in side["elements"].values())
    )
    report["gate"] = "regression" if regressions else "review" if uncertain else "pass"
    return report


def markdown(report):
    lines = ["# Editorial evaluation", "", f"Reference tier **{markdown_text(report['tier'])}** (unverified declaration)",
             "", f"Source binding **{report['source_binding']}**",
             "", f"Gate result **{report['gate']}**", ""]
    if note := report.get("tier_note"):
        lines.extend([note, ""])
    lines.extend(["| Measure | Baseline | Candidate |", "|---|---:|---:|"])
    for label, key in (("Raw character edits", "raw_metrics"),
                       ("Editorial character edits", "editorial_metrics")):
        cells = []
        for name in ("baseline", "candidate"):
            side = report[name]
            counts = side[key]
            qualifier = " upper bound" if counts["bounded"] else ""
            refusal = " · Refused" if side["refused"] else ""
            cells.append(f"{counts['edits']} / {counts['ref_chars']}{qualifier}{refusal}")
        lines.append(f"| {label} | {' | '.join(cells)} |")
    lines.extend(["", "| Element | Disposition | Baseline | Candidate |",
                  "|---|---|---|---|"])
    for key, element in report["elements"].items():
        a, b = (report[side]["elements"][key]["status"] for side in ("baseline", "candidate"))
        lines.append(f"| {markdown_text(key)} | {element['disposition']} | {a} | {b} |")
    for item in report["regressions"]:
        key = markdown_text(item.get("element", "Pair"))
        lines.extend(["", f"- **{key}** · {item['reason']}"])
    if report["candidate"]["unexplained_spans"]:
        lines.extend(["", "Candidate contains text outside credited required spans. "
                      "See unexplained spans in editorial.json."])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--annotations", required=True, type=Path)
    parser.add_argument("--pdf", type=Path, help="PDF required by a PDF-bound plan")
    for name in ("baseline", "candidate"):
        parser.add_argument(f"--{name}", required=True, help="EPUB path or - for explicit refusal")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args()
    try:
        annotations = args.annotations.read_bytes()
        report = evaluate(
            args.reference.read_bytes(), json.loads(annotations, object_pairs_hook=unique_fields),
            *(None if path == "-" else Path(path) for path in (args.baseline, args.candidate)),
            pdf=args.pdf.read_bytes() if args.pdf is not None else None,
        )
        report["annotations_sha256"] = digest(annotations)
        args.out.mkdir(parents=True, exist_ok=True)
        outputs = {"editorial.json": json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                   "editorial.md": markdown(report)}
        if any((args.out / name).exists() for name in outputs):
            raise ValueError("Choose a new editorial output directory")
        for name, content in outputs.items():
            with (args.out / name).open("x", encoding="utf-8") as stream:
                stream.write(content)
    except (ValueError, OSError, RuntimeError, BadZipFile, ET.ParseError, KeyError, AttributeError) as exc:
        parser.exit(1, f"Editorial evaluation failed: {exc}\n")
    if args.gate:
        return {"pass": 0, "regression": 2, "review": 3}[report["gate"]]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
