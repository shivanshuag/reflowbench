# Adapted for ReflowBench from Vermicell EPUB converters (see NOTICE).
"""Compare two sets of EPUBs against shared text references. See README.md."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from filecmp import cmp
import json
from pathlib import Path
from string import punctuation
import subprocess
import sys

from jsonschema import Draft202012Validator

from .epub import read_epub, score_structure
from .metrics import score


SIDES = ("before", "after")
MULTI_VALUE_FACETS = {"languages": "language", "scripts": "script"}
SINGLE_VALUE_FACETS = ("type", "direction", "tier")
FACETS = (*MULTI_VALUE_FACETS.values(), *SINGLE_VALUE_FACETS, "multilingual")
METADATA = (*MULTI_VALUE_FACETS, *SINGLE_VALUE_FACETS, "multilingual")
LOWER = {
    "literal_edits", "edits", "substitutions", "deletions", "insertions", "reflow_edits",
    "missing_spaces", "extra_spaces", "joins", "splits", "missing_chars",
    "extra_chars", "book_broken_links", "book_broken_nav", "refused",
}


_TRUTH_VALIDATOR = Draft202012Validator(json.loads(
    (Path(__file__).resolve().parent / "schemas" / "truth.schema.json").read_text(encoding="utf-8")
))


def valid_truth(truth):
    """Reject malformed structural annotations, even on unscored rows."""
    return _TRUTH_VALIDATOR.is_valid(truth)


def nonempty_string(value):
    return isinstance(value, str) and bool(value.strip())


def validate_metadata(item, line):
    for field in MULTI_VALUE_FACETS:
        if field in item and not (
            isinstance(item[field], list) and all(map(nonempty_string, item[field]))
        ):
            raise ValueError(f"line {line}: invalid {field}")
    for field in SINGLE_VALUE_FACETS:
        if field in item and not nonempty_string(item[field]):
            raise ValueError(f"line {line}: invalid {field}")
    if "multilingual" in item and not isinstance(item["multilingual"], bool):
        raise ValueError(f"line {line}: invalid multilingual")


def manifest(path):
    entries = []
    seen = set()
    for line, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        item = json.loads(raw)
        if not isinstance(item, dict):
            raise ValueError(f"line {line}: expected an object")
        for field in ("id", "reference", *SIDES):
            if field in SIDES and field in item and item[field] is None:
                continue
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError(f"line {line}: missing or invalid {field}")
            if field != "id":
                item[field] = path.parent / item[field]
                if not item[field].is_file():
                    raise ValueError(f"line {line}: missing {field} file")
        if item["id"] in seen:
            raise ValueError(f"line {line}: duplicate id")
        seen.add(item["id"])
        if not isinstance(item.get("group", ""), str):
            raise ValueError(f"line {line}: invalid group")
        validate_metadata(item, line)
        if not valid_truth(item.get("truth", {})):
            raise ValueError(f"line {line}: invalid truth")
        for side in SIDES:
            ledger = item.get("ledger_" + side, {})
            if not isinstance(ledger, dict) or any(
                type(v) is not int or v < 0 for v in ledger.values()
            ):
                raise ValueError(f"line {line}: invalid {side} ledger")
        entries.append(item)
    if not entries:
        raise ValueError("empty manifest")
    return entries


def reference_text(path, pdftotext):
    if path.suffix.lower() == ".pdf":
        return subprocess.run(
            [pdftotext, "-enc", "UTF-8", str(path.resolve()), "-"],
            capture_output=True, check=True, timeout=300,
        ).stdout.decode("utf-8")
    return path.read_bytes().decode("utf-8-sig")


def evaluate(reference, path, truth, usable, exact, samples, limit):
    result = {
        "emitted": int(path is not None), "refused": int(path is None),
        "scored": int(usable), "empty_reference": int(not usable),
    }
    if not usable:
        return result
    if path is None:
        book = {"text": "", "headings": [], "tables": [], "counts": {}}
    else:
        book = read_epub(path)
    orders = [(reference, truth)]
    if alternatives := truth.get("alternate_reading_orders"):
        passages = truth["passages"]
        # Keep every part of the canonical reference, changing only the approved
        # passage positions. Distinct, unambiguous spans prevent partial matches.
        separators = []
        cursor = 0
        for passage in passages:
            start = reference.find(passage, cursor)
            if start < 0 or reference.find(passage) != start or reference.find(passage, start + 1) >= 0:
                raise ValueError("Reading-order passages must occur exactly once, in canonical order")
            separators.append(reference[cursor:start])
            cursor = start + len(passage)
        for alternate in alternatives:
            if Counter(alternate) != Counter(passages):
                raise ValueError("Alternate reading orders must permute all canonical passages")
            reordered = "".join(prefix + passage for prefix, passage in zip(separators, alternate, strict=True))
            orders.append((reordered + reference[cursor:], {**truth, "passages": alternate}))
    best = None
    for text, structure in orders:
        notes = []
        options = {"samples": notes, "limit": limit} if limit else {}
        metrics = score(text, book["text"], exact=exact, **options)
        probes = score_structure(book, structure)
        distance = metrics["edits"] / max(1, metrics["ref_chars"])
        ordered = probes.get("passages_ordered", 0) / max(1, probes.get("passages_expected", 0))
        rank = (distance, -ordered)
        if best is None or rank < best[0]:
            best = rank, metrics, probes, notes
    _, metrics, probes, notes = best
    if samples is not None:
        samples.extend(notes)
    result.update(metrics)
    result.update(probes)
    result.update({"book_" + k: v for k, v in book["counts"].items()})
    return result


def compare(item, pdftotext, exact=False, limit=0):
    ref = reference_text(item["reference"], pdftotext)
    usable = bool(ref.strip())
    row = {"id": item["id"], "group": item.get("group", "default")}
    row.update({field: item[field] for field in METADATA if field in item})
    a, b = item["before"], item["after"]
    identical = a == b or (a is not None and b is not None and cmp(a, b, shallow=False))
    truth = item.get("truth", {})
    notes = {side: [] for side in SIDES}
    for side in SIDES:
        if side == "after" and identical:
            row[side] = row["before"].copy()
            notes[side] = notes["before"]
        else:
            row[side] = evaluate(
                ref, item[side], truth, usable, exact, notes[side] if limit else None, limit
            )
    if limit:
        row["samples"] = notes
    for side in SIDES:
        ledger = item.get("ledger_" + side, {})
        row[side].update({"ledger_" + k: v for k, v in ledger.items()})
    return row


def section():
    return {"documents": 0, "before": Counter(), "after": Counter(), "changes": {}}


def add(section, row):
    section["documents"] += 1
    a, b = row["before"], row["after"]
    section["before"].update(a)
    section["after"].update(b)
    for key in a.keys() | b.keys():
        counts = section["changes"].setdefault(key, {"higher": 0, "lower": 0, "same": 0})
        delta = b.get(key, 0) - a.get(key, 0)
        counts["higher" if delta > 0 else "lower" if delta < 0 else "same"] += 1
        # A higher object count need not indicate better quality.
        if key in LOWER or (not key.startswith("ledger_") and (
            key.startswith("matched_") or key.endswith(("_matched", "_ordered"))
        )):
            counts["better"] = counts["lower" if key in LOWER else "higher"]
            counts["worse"] = counts["higher" if key in LOWER else "lower"]


def subsets():
    return {"all": section(), "paired": section()}


def facet_values(row):
    for field, facet in MULTI_VALUE_FACETS.items():
        for value in dict.fromkeys(row.get(field, [])):
            yield facet, value
    for field in SINGLE_VALUE_FACETS:
        if field in row:
            yield field, row[field]
    if "multilingual" in row:
        yield "multilingual", "true" if row["multilingual"] else "false"


def update(summary, row):
    group = summary["groups"].setdefault(row["group"], subsets())
    targets = [summary["overall"], group]
    for facet, value in facet_values(row):
        targets.append(summary["facets"][facet].setdefault(value, subsets()))
    for target in targets:
        add(target["all"], row)
        if row["before"]["scored"] and all(row[s]["emitted"] for s in SIDES):
            add(target["paired"], row)


def rate(values, prefix=""):
    n = values.get(prefix + "ref_chars", 0)
    return f'{100 * values[prefix + "edits"] / n:.5f}%' if n else "—"


def markdown_text(value):
    # Entities keep user-supplied punctuation out of Markdown and HTML syntax.
    text = " ".join(value.split())
    return "".join(
        f"&#{ord(char)};" if char in punctuation else char for char in text if char.isprintable()
    )


def document_score(values):
    if values["scored"]:
        cell = f"{rate(values)} ({values['edits']:,} / {values['ref_chars']:,})"
        if values["bounded"]:
            cell += " upper bound"
    else:
        cell = "Unscored"
    if values["refused"]:
        cell += " · Refusal"
    return cell


def markdown(summary, documents=()):
    lines = ["# Content fidelity", ""]
    tiers = summary["facets"].get("tier", {})
    if "model-draft" in tiers:
        lines.extend([
            "**Model-draft references.** Scores for this tier measure agreement with model transcriptions.",
            "",
        ])
        if len(tiers) > 1 or tiers["model-draft"]["all"]["documents"] < summary["overall"]["all"]["documents"]:
            lines.extend([
                "**Mixed reference tiers.** Overall scores combine model-draft documents with other documents. "
                "See the Tier rows for separate scores.",
                "",
            ])
    labels = summary.get("labels")
    if labels:
        lines.extend([
            f"**Before** {markdown_text(labels['before'])}",
            "",
            f"**After** {markdown_text(labels['after'])}",
            "",
        ])
    lines.extend([
        "Character error rates divide total edits by reference characters. Lower is better.",
        "All includes refusals as empty output. Paired requires two EPUBs.",
        "Blank references are excluded from both rates. Documents with bounded alignments "
        "contribute upper bounds to the rates.",
        "Language and script rows may overlap. Their distinct document counts are not additive.", "",
        "| Scope | Value | Set | Scored | EPUBs before → after | Literal error before → after | Character error before → after | "
        "Reflow error before → after | Fewer / more edits | Bounded before → after¹ |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    sections = [("Overall", "—", summary["overall"])]
    sections.extend(("Group", label, group) for label, group in sorted(summary["groups"].items()))
    for facet, groups in summary["facets"].items():
        sections.extend((facet.capitalize(), label, group) for label, group in sorted(groups.items()))
    for scope, label, group in sections:
        label = " ".join(label.split()).replace("|", "&#124;")
        for name, data in group.items():
            a, b = data["before"], data["after"]
            def pair(key):
                return f"{a[key]} → {b[key]}"
            delta = data["changes"].get("edits", Counter())
            lines.append(
                f"| {scope} | {label} | {name} | {a['scored']}/{data['documents']} | {pair('emitted')} "
                f"| {rate(a, 'literal_')} → {rate(b, 'literal_')} "
                f"| {rate(a)} → {rate(b)} | {rate(a, 'reflow_')} → {rate(b, 'reflow_')} "
                f"| {delta['lower']} / {delta['higher']} | {pair('bounded')} |"
            )
    lines += ["", "¹ Primary character alignment. See summary.json for literal and reflow bounds.",
              "", "## Overall counts", "",
              "| Measure | Before | After | Higher / lower |",
              "|---|---:|---:|---:|"]
    total = summary["overall"]["all"]
    for k, d in sorted(total["changes"].items()):
        lines.append(f"| {k} | {total['before'][k]} | {total['after'][k]} "
                     f"| {d['higher']} / {d['lower']} |")
    lines += ["", f"Documents flagged for review: {summary['regressed_documents']}. "
              "See regressions.json for per-document deltas."]
    if labels:
        before, after = (markdown_text(labels[side]) for side in SIDES)
        lines.extend([
            "", "## Per-document character error rate", "",
            "Each percentage is followed by edits / reference characters.",
            "",
            f"| Document | {before} (before) | {after} (after) |",
            "|---|---:|---:|",
        ])
        for identifier, before_cell, after_cell in sorted(documents):
            lines.append(f"| {markdown_text(identifier)} | {before_cell} | {after_cell} |")
    return "\n".join(lines) + "\n"


def regression_reasons(row):
    """Only compare directional quality signals with the same reference."""
    a, b = row["before"], row["after"]
    if not (a["scored"] and b["scored"]):
        return {}
    changes = {}
    for key in ("edits", "book_broken_links", "book_broken_nav"):
        extra = b.get(key, 0) - a.get(key, 0)
        if extra > 0:
            changes[f"more_{key}"] = extra
    for key, count in a.items():
        if key.endswith("_ordered") and not key.startswith(("book_", "ledger_")):
            lost = count - b[key]
            if lost > 0:
                changes[f"fewer_{key}"] = lost
    return changes


def run(path, out, jobs, pdftotext, exact=False, limit=0, *, before_label=None, after_label=None):
    labels = None
    if before_label is not None or after_label is not None:
        values = (before_label, after_label)
        if not all(isinstance(label, str) and label.strip() and label.isprintable() for label in values):
            raise ValueError("supply both --before-label and --after-label as nonblank, printable names")
        labels = {side: label.strip() for side, label in zip(SIDES, values)}

    if limit < 0:
        raise ValueError("samples must be nonnegative")
    items = manifest(path)
    out.mkdir(parents=True, exist_ok=True)
    if any((out / name).exists() for name in ("results.jsonl", "regressions.json", "summary.md", "summary.json")):
        raise ValueError("choose a new output directory")
    summary = {
        "exact": exact,
        "overall": subsets(),
        "groups": {},
        "facets": {facet: {} for facet in FACETS},
    }
    documents = []
    if labels:
        summary["labels"] = labels
    regressions = {}
    with (out / "results.jsonl").open("x", encoding="utf-8") as stream:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            tasks = {pool.submit(compare, item, pdftotext, exact, limit): item["id"] for item in items}
            for index, future in enumerate(as_completed(tasks), 1):
                try:
                    row = future.result()
                except Exception as exc:
                    for task in tasks:
                        task.cancel()
                    hint = " Check --exact size limits." if exact and isinstance(exc, ValueError) else ""
                    raise RuntimeError(
                        f"{tasks[future]} failed ({type(exc).__name__}).{hint}"
                    ) from None
                update(summary, row)
                if labels:
                    documents.append((row["id"], document_score(row["before"]), document_score(row["after"])))
                reasons = regression_reasons(row)
                if reasons:
                    regressions[row["id"]] = reasons
                print(json.dumps(row, sort_keys=True), file=stream, flush=True)
                if index % 25 == 0 or index == len(tasks):
                    print(f"{index}/{len(tasks)} compared", file=sys.stderr, flush=True)
    summary["regressed_documents"] = len(regressions)
    (out / "regressions.json").write_text(
        json.dumps(regressions, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    (out / "summary.md").write_text(markdown(summary, documents), encoding="utf-8")
    tmp = out / "summary.json.tmp"
    tmp.write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out / "summary.json")
    return len(regressions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, choices=(1, 2), default=1)
    parser.add_argument("--pdftotext", default="pdftotext")
    parser.add_argument("--exact", action="store_true",
                        help="require unsegmented edit distance, abort if too large")
    parser.add_argument("--samples", type=int, default=0,
                        help="include up to N code point edits per side in each result")
    parser.add_argument("--fail-on-regression", action="store_true",
                        help="exit 2 after reporting any document-level regression")
    parser.add_argument("--before-label", help="display name for the before run")
    parser.add_argument("--after-label", help="display name for the after run")
    args = parser.parse_args()
    if (args.before_label is None) != (args.after_label is None):
        parser.error("--before-label and --after-label must be supplied together")
    try:
        count = run(
            args.manifest, args.out, args.jobs, args.pdftotext, args.exact, args.samples,
            before_label=args.before_label, after_label=args.after_label,
        )
        if count and args.fail_on_regression:
            parser.exit(2, f"{count} regressed documents. See regressions.json.\n")
    except (ValueError, RuntimeError, OSError) as error:
        parser.exit(1, f"{error}\n")
