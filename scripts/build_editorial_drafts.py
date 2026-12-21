"""Build local PDF-bound editorial drafts from existing rendered-page packs."""

import argparse
import json
from pathlib import Path

from reflowbench.annotations import _json as canonical_annotation_json
from reflowbench.editorial import digest, load_plan, pdf_page_count, unique_fields


TIER = "model-draft"


def read_json(data):
    return json.loads(data, object_pairs_hook=unique_fields)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def disposition(region, text):
    if region["kind"] == "table":
        return {"disposition": "visual", "reason": "Verify table relationships and accessible equivalents."}
    if region["kind"] == "figure" and text:
        return {"disposition": "visual", "reason": "Verify the graphic and its accessible alternative."}
    return {"disposition": "retain"}


def build_pack(pack, output, profile=None, ledger=None):
    profile = profile or {}
    metadata_bytes = (pack / "candidate.jsonl").read_bytes()
    metadata = read_json(metadata_bytes)
    if metadata["id"] != pack.name:
        raise ValueError(f"{pack}: candidate ID differs from pack directory")
    pdf = (pack / "source.pdf").read_bytes()
    plan = {"version": 1, "tier": TIER, "pdf_sha256": metadata["sha256"], "elements": []}
    page_count = pdf_page_count(plan, pdf)
    expected = {f"{page}.json" for page in range(1, page_count + 1)}
    pages_dir = pack / "pages"
    if {page.name for page in pages_dir.glob("*.json")} != expected:
        raise ValueError(f"{pack}: expected one page annotation per PDF page")
    ledger_version = None
    if ledger is not None:
        documents = {item["id"]: item for item in ledger["documents"]}
        if len(documents) != len(ledger["documents"]):
            raise ValueError("Duplicate document IDs in prior ledger")
        ledger_version = documents.get(pack.name)
    ledger_pages = {}
    if ledger_version is not None:
        if ledger_version["source_sha256"] != plan["pdf_sha256"]:
            raise ValueError(f"{pack}: ledger PDF digest mismatch")
        ledger_pages = {item["page"]: item for item in ledger_version["pages"]}
        if len(ledger_version["pages"]) != page_count or set(ledger_pages) != set(range(1, page_count + 1)):
            raise ValueError(f"{pack}: ledger page coverage mismatch")

    decisions = dict(profile.get("elements", {}))
    chunks = []
    cursor = 0
    page_records = []
    visuals = []
    for page in range(1, page_count + 1):
        annotation = (pages_dir / f"{page}.json").read_bytes()
        image = (pages_dir / f"{page}.png").read_bytes()
        draft = read_json(annotation)
        page_record = {
            "page": page, "annotation_sha256": digest(annotation), "image_sha256": digest(image),
            "status": draft["status"], "unresolved": draft.get("unresolved", []),
        }
        if (draft["page"] != page or draft["pdf_sha256"] != plan["pdf_sha256"]
                or draft["image_sha256"] != page_record["image_sha256"]):
            raise ValueError(f"{pack} page {page}: annotation binding mismatch")
        if draft["status"] != "text":
            raise ValueError(f"{pack} page {page}: reviewed text draft required")
        if page in ledger_pages:
            canonical_digest = digest(canonical_annotation_json({"candidate": metadata, "annotation": draft}))
            expected_page = {"page": page, "status": draft["status"], "annotation_sha256": canonical_digest,
                             "image_sha256": page_record["image_sha256"]}
            if expected_page != ledger_pages[page]:
                raise ValueError(f"{pack} page {page}: ledger evidence mismatch")
            page_record["prior_annotation_sha256"] = canonical_digest
        page_records.append(page_record)
        region_texts = []
        first_element = len(plan["elements"])
        for index, region in enumerate(draft["regions"], 1):
            key = f"p{page:03d}-r{index:03d}"
            anchor = {"page": page, "bbox": region["bbox"]}
            x0, y0, x1, y1 = anchor["bbox"]
            if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                raise ValueError(f"{pack} {key}: invalid normalized bbox")
            text = region.get("text", "")
            override = decisions.pop(key, {})
            if set(override) - {"disposition", "reason", "after", "visual_obligation"}:
                raise ValueError(f"{pack} {key}: invalid profile fields")
            visual_reason = override.get("visual_obligation")
            if visual_reason is None and region["kind"] in {"figure", "table"}:
                visual_reason = disposition(region, text)["reason"] if text else "Verify the graphic and its role."
            if visual_reason:
                visuals.append({"id": key, "kind": region["kind"], **anchor, "obligation": visual_reason})
            if not text:
                if not visual_reason:
                    raise ValueError(f"{pack} {key}: textless region requires a visual obligation")
                if set(override) - {"visual_obligation"}:
                    raise ValueError(f"{pack} {key}: text decision for empty region")
                continue
            chunk = text + "\n"
            region_texts.append(text)
            chunks.append(chunk)
            default = disposition(region, text)
            decision = {key: value for key, value in override.items() if key != "visual_obligation"}
            plan["elements"].append({"id": key, **anchor, "start": cursor, "end": cursor + len(chunk),
                                     **(decision or default)})
            cursor += len(chunk)
        if "\n".join(region_texts) != draft["transcription"] or not region_texts:
            raise ValueError(f"{pack} page {page}: regions do not reconstruct the page transcription")
        if draft.get("unresolved") and not any(
            item["disposition"] == "needs-review" for item in plan["elements"][first_element:]
        ):
            raise ValueError(f"{pack} page {page}: unresolved draft requires a needs-review decision")
        # Expand the separator between pages while keeping contiguous code-point spans.
        chunks[-1] += "\n"
        plan["elements"][-1]["end"] += 1
        cursor += 1
    if decisions:
        raise ValueError(f"{pack}: unknown region IDs {sorted(decisions)}")
    chunks[-1] = chunks[-1][:-1]
    plan["elements"][-1]["end"] -= 1
    reference = "".join(chunks).encode()
    plan["source_sha256"] = digest(reference)
    if ledger_version is not None and ledger_version["reference_sha256"] != plan["source_sha256"]:
        raise ValueError(f"{pack}: ledger reference digest mismatch")
    _, _, target_order = load_plan(reference, plan, pdf)
    plan_data = json_bytes(plan)
    evidence = {
        "version": 1, "id": pack.name, "tier": TIER, "approval": None,
        "source": {**metadata, "scope": "Exact supplied PDF, all pages", "page_count": page_count,
                   "metadata_sha256": digest(metadata_bytes)},
        "rights": {"reported_license": metadata.get("licence"), "redistribution_review": "pending",
                   "scope": "Local evaluation. Recheck attribution, embedded works and derivative rights before release."},
        "transcription": {
            "method": "Existing model page drafts assembled in page and region order",
            "reference_sha256": digest(reference), "pages": page_records,
            "prior_ledger_status": ("not supplied" if ledger is None else
                                    "listed" if ledger_version is not None else "not listed"),
            "model": ledger.get("model") if ledger_version is not None else None,
        },
        "editorial": {"plan_sha256": digest(plan_data), "target_order": target_order,
                      "rationales": profile.get("rationales", {})},
        "visual_obligations": visuals + profile.get("visual_obligations", []),
        "limitations": [
            "Page and region anchors come from draft annotations and require independent source review.",
            "Structural semantics, visual fidelity, reading order and accessibility require separate review.",
            *profile.get("limitations", []),
        ],
    }
    for obligation in evidence["visual_obligations"]:
        x0, y0, x1, y1 = obligation["bbox"]
        if not (1 <= obligation["page"] <= page_count and 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
            raise ValueError(f"{pack}: invalid visual obligation anchor")
    output.mkdir(parents=True, exist_ok=True)
    (output / "reference.txt").write_bytes(reference)
    (output / "plan.json").write_bytes(plan_data)
    (output / "evidence.json").write_bytes(json_bytes(evidence))
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Directory containing source packs")
    parser.add_argument("--output", type=Path, required=True, help="Directory for generated packs")
    parser.add_argument("--profiles", type=Path, help="Optional JSON with per-document draft decisions")
    parser.add_argument("--ledger", type=Path, help="Optional prior transcription ledger")
    args = parser.parse_args()
    profiles = read_json(args.profiles.read_bytes()) if args.profiles else {}
    ledger = read_json(args.ledger.read_bytes()) if args.ledger else None
    packs = sorted(path.parent for path in args.input.glob("*/candidate.jsonl"))
    if not packs:
        parser.error("input has no candidate packs")
    if args.input.resolve() == args.output.resolve():
        parser.error("input and output must differ")
    unknown = set(profiles) - {pack.name for pack in packs}
    if unknown:
        parser.error(f"profiles for unknown packs: {sorted(unknown)}")
    for pack in packs:
        build_pack(pack, args.output / pack.name, profiles.get(pack.name), ledger)


if __name__ == "__main__":
    main()
