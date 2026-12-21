"""Inventory and probe local editorial drafts and synthetic controls offline."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from reflowbench.editorial import REQUIRED, REVIEW, digest, load_plan, locate, unique_fields
from reflowbench.editorial_controls import generate
from reflowbench.epub import _label, read_epub


def read_json(data):
    return json.loads(data, object_pairs_hook=unique_fields)


def phrase_hits(text, phrase):
    left = r"(?<!\w)" if re.match(r"\w", phrase) else ""
    right = r"(?!\w)" if re.search(r"\w$", phrase) else ""
    return len(list(re.finditer(left + "(?=" + re.escape(phrase) + right + ")", text)))


def diagnose(raw, elements, order):
    text = _label(raw)
    lines = Counter(_label(line) for line in raw.splitlines())
    reviewed = [e["phrase"] for e in elements.values() if e["disposition"] in REVIEW]
    intended = [elements[key]["phrase"] for key in order]
    numeric = {
        key: e for key, e in elements.items()
        if e["disposition"] == "exclude" and e["phrase"].isdecimal()
    }
    low_specificity = {
        key for key, e in elements.items()
        if e["disposition"] == "exclude" and not any(c.isalnum() for c in e["phrase"])
    }
    # Keep numeric and punctuation-only probes out of overlap attribution.
    excluded_probes = numeric.keys() | low_specificity
    locatable = {key: e for key, e in elements.items() if key not in excluded_probes}
    states, unexplained = locate(text, locatable, order)
    folios = []
    for key, e in numeric.items():
        token = e["phrase"]
        occurrences = phrase_hits(text, token)
        collision = any(phrase_hits(phrase, token) for phrase in intended + reviewed)
        standalone = lines[token]
        if not occurrences:
            status = "no-exact-token"
        elif collision:
            status = "source-text-collision"
        elif standalone:
            status = "standalone-folio-candidate"
        else:
            status = "inline-token-unresolved"
        folios.append({"element": key, "token": token, "status": status,
                       "token_hits": occurrences, "standalone_hits": standalone})

    groups = defaultdict(list)
    for key, e in locatable.items():
        if e["disposition"] not in REVIEW:
            groups[e["phrase"]].append(key)
    phrase_findings = []
    for phrase, keys in groups.items():
        hits = len(states[keys[0]]["observed_spans"])
        required = sum(elements[key]["disposition"] in REQUIRED for key in keys)
        if hits == 0 or any(phrase_hits(other, phrase) for other in reviewed):
            continue
        other_matches = any(other != phrase and phrase_hits(other, phrase)
                            for other in groups)
        overlaps = any(
            start < peer_end and peer_start < end
            for start, end in states[keys[0]]["observed_spans"]
            for other, peer_keys in groups.items() if other != phrase
            for peer_start, peer_end in states[peer_keys[0]]["observed_spans"]
        )
        if other_matches or overlaps:
            continue
        if required == 0:
            kind = "excluded-phrase-present"
        elif required == len(keys) and hits > required:
            kind = "extra-required-phrase-occurrences"
        else:
            continue
        phrase_findings.append({"kind": kind, "elements": keys, "occurrences": hits,
                                "expected_required": required})
    return {
        "element_status_counts": dict(Counter(item["status"] for item in states.values())),
        "elements": states,
        "phrase_findings": phrase_findings,
        "numeric_exclusions": folios,
        "low_specificity_exclusions": sorted(low_specificity),
        "unexplained_span_count": len(unexplained),
    }


def diagnose_epub(path, elements, order):
    return {"status": "diagnosed", "epub_sha256": digest(path.read_bytes()),
            **diagnose(read_epub(path)["text"], elements, order)}


def inspect_pack(pack, pdf, output_dirs):
    item = {"id": pack.name, "eligible": False, "outputs": []}
    try:
        reference = (pack / "reference.txt").read_bytes()
        plan_data = (pack / "plan.json").read_bytes()
        plan = read_json(plan_data)
        evidence = read_json((pack / "evidence.json").read_bytes())
        _, elements, order = load_plan(reference, plan, pdf.read_bytes())
        if (evidence["id"] != pack.name or evidence["tier"] != plan["tier"]
                or evidence["source"]["sha256"] != plan["pdf_sha256"]
                or evidence["transcription"]["reference_sha256"] != plan["source_sha256"]
                or evidence["editorial"]["plan_sha256"] != digest(plan_data)
                or evidence["editorial"]["target_order"] != order):
            raise ValueError("Draft evidence does not bind to this pack")
        item.update({"tier": plan["tier"], "pdf_sha256": plan["pdf_sha256"],
                     "reference_sha256": plan["source_sha256"], "plan_sha256": digest(plan_data),
                     "reading_order": order,
                     "eligibility_reason": ("no editorial approval recorded"
                                            if evidence["approval"] is None else
                                            "approval claim has no verified editorial review record")})
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        item.update({"eligibility_reason": "invalid or unreadable draft pack", "error": str(exc)})
        return item

    for directory in output_dirs:
        output = {"directory": str(directory)}
        epub = directory / f"{pack.name}.epub"
        refusal = directory / f"{pack.name}.refusal.json"
        try:
            if epub.exists() and refusal.exists():
                raise ValueError("Both EPUB and refusal artifacts exist")
            if epub.exists():
                output.update(diagnose_epub(epub, elements, order))
            elif refusal.exists():
                data = refusal.read_bytes()
                output.update({"status": "refused", "artifact_sha256": digest(data),
                               "refusal": read_json(data)})
            else:
                output["status"] = "missing"
        except (OSError, ValueError, RuntimeError, KeyError, AttributeError, ParseError, BadZipFile) as exc:
            output.update({"status": "invalid-output", "error": str(exc)})
        item["outputs"].append(output)
    return item


def controls(root):
    outcomes = {}
    for key, collision in (("ordinary", False), ("header-collision", True)):
        folder = root / key
        generate(folder, collision=collision)
        _, elements, order = load_plan((folder / "reference.txt").read_bytes(),
                                       read_json((folder / "annotations.json").read_bytes()),
                                       (folder / "source.pdf").read_bytes())
        outcomes[key] = {label: diagnose_epub(folder / f"{label}.epub", elements, order)
                         for label in ("clean", "damaged")}
    return outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drafts", required=True, type=Path)
    parser.add_argument("--pdf-packs", required=True, type=Path)
    parser.add_argument("--outputs", required=True, nargs="+", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    packs = sorted(path for path in args.drafts.iterdir() if path.is_dir())
    if not packs:
        parser.error("no draft packs found")
    args.out.mkdir(parents=True, exist_ok=False)
    inventory = [inspect_pack(pack, args.pdf_packs / pack.name / "source.pdf", args.outputs)
                 for pack in packs]
    report = {
        "status": "provisional diagnostics",
        "reviewed_eligible": [],
        "first_eligible_comparison": "blocked: no independently approved editorial target",
        "inventory": inventory,
        "output_counts": dict(Counter(output["status"] for item in inventory
                                      for output in item["outputs"])),
        "synthetic_controls": controls(args.out / "controls"),
    }
    (args.out / "pilot.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
