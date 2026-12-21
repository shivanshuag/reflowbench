"""Prepare and verify local review packs for public PDF candidates."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unicodedata

from .catalog import load_catalog
from .registry import _unique_keys, load_manifest


REGION_KINDS = {
    "body", "heading", "caption", "figure", "table", "equation", "sidebar",
    "header", "footer", "footnote", "other",
}
RENDER_DPI = 144


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)


def _json(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")


def _write(path: Path, value) -> None:
    path.write_bytes(_json(value) + b"\n")


def _hash(data: bytes) -> str:
    return sha256(data).hexdigest()


def _pdf(data: bytes):
    try:
        import pymupdf
    except ImportError as error:
        raise ValueError("annotation commands require PyMuPDF") from error
    if not data.startswith(b"%PDF-"):
        raise ValueError("source is not a PDF")
    doc = pymupdf.open(stream=data, filetype="pdf")
    if not doc.page_count or doc.needs_pass:
        doc.close()
        raise ValueError("source PDF must have pages and open without a password")
    return doc


def _png(page) -> bytes:
    return page.get_pixmap(dpi=RENDER_DPI, alpha=False).tobytes("png")


def _target(out: Path):
    if out.exists() or out.is_symlink():
        raise ValueError(f"output already exists: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=out.parent)


def prepare(catalog: Path, identifier: str, pdf: Path, out: Path) -> Path:
    """Render every source page and initialize human-editable annotation files."""
    candidate = next((r for r in load_catalog([catalog]) if r["id"] == identifier), None)
    if candidate is None:
        raise ValueError(f"candidate not found: {identifier}")
    data = pdf.read_bytes()
    if _hash(data) != candidate["sha256"]:
        raise ValueError("source PDF SHA-256 does not match the candidate")
    with _pdf(data) as doc, _target(out) as temp:
        stage = Path(temp)
        (stage / "pages").mkdir()
        (stage / "approvals").mkdir()
        (stage / "source.pdf").write_bytes(data)
        _write(stage / "candidate.jsonl", candidate)
        for page in doc:
            number = page.number + 1
            png = _png(page)
            (stage / "pages" / f"{number}.png").write_bytes(png)
            _write(stage / "pages" / f"{number}.json", {
                "page": number,
                "pdf_sha256": candidate["sha256"],
                "image_sha256": _hash(png),
                "status": "text",
                "reason": "",
                "transcription": "",
                "regions": [],
                "unresolved": [],
            })
        stage.rename(out)
    return out


def _candidate(pack: Path) -> dict:
    rows = load_catalog([pack / "candidate.jsonl"])
    if len(rows) != 1:
        raise ValueError("review pack must contain exactly one candidate")
    return rows[0]


def _source(pack: Path, candidate: dict) -> bytes:
    data = (pack / "source.pdf").read_bytes()
    if _hash(data) != candidate["sha256"]:
        raise ValueError("review pack source PDF SHA-256 changed")
    return data


def _annotation(pack: Path, page, candidate: dict) -> tuple[dict, str]:
    number = page.number + 1
    annotation = _read(pack / "pages" / f"{number}.json")
    fields = {
        "page", "pdf_sha256", "image_sha256", "status", "reason",
        "transcription", "regions", "unresolved",
    }
    if not isinstance(annotation, dict) or set(annotation) != fields:
        raise ValueError(f"page {number}: invalid annotation fields")
    if type(annotation["page"]) is not int or annotation["page"] != number:
        raise ValueError(f"page {number}: incorrect page number")
    if annotation["pdf_sha256"] != candidate["sha256"]:
        raise ValueError(f"page {number}: stale PDF digest")
    image = (pack / "pages" / f"{number}.png").read_bytes()
    if annotation["image_sha256"] != _hash(image) or image != _png(page):
        raise ValueError(f"page {number}: stale or changed image")
    text = annotation["transcription"]
    status, reason = annotation["status"], annotation["reason"]
    if not isinstance(text, str) or not isinstance(reason, str):
        raise ValueError(f"page {number}: invalid transcription or reason")
    if status == "text":
        if not text.strip() or reason.strip():
            raise ValueError(f"page {number}: transcription is blank or reason is unexpected")
    elif status == "no-text":
        if text.strip() or not reason.strip():
            raise ValueError(f"page {number}: no-text status requires a reason and empty transcription")
    else:
        raise ValueError(f"page {number}: invalid status")
    if annotation["unresolved"] != []:
        raise ValueError(f"page {number}: unresolved review items")
    regions = annotation["regions"]
    if not isinstance(regions, list) or (status == "text" and not regions):
        raise ValueError(f"page {number}: at least one region is required")
    for region in regions:
        if (
            not isinstance(region, dict)
            or not {"bbox", "kind"} <= region.keys() <= {"bbox", "kind", "text"}
            or not isinstance(region["kind"], str)
            or region["kind"] not in REGION_KINDS
        ):
            raise ValueError(f"page {number}: invalid region fields or kind")
        bbox = region["bbox"]
        if (
            not isinstance(bbox, list)
            or len(bbox) != 4
            or any(type(value) not in (int, float) or not 0 <= value <= 1 for value in bbox)
            or not (bbox[0] < bbox[2] and bbox[1] < bbox[3])
        ):
            raise ValueError(f"page {number}: invalid normalized bounding box")
        if "text" in region:
            label = region["text"]
            if not isinstance(label, str) or not label.strip():
                raise ValueError(f"page {number}: invalid region text")
            if " ".join(label.split()) not in " ".join(text.split()):
                raise ValueError(f"page {number}: region text differs from transcription")
    return annotation, _hash(_json({"candidate": candidate, "annotation": annotation}))


def digest(pack: Path, number: int) -> str:
    """Compute the candidate and page digest a reviewer is about to approve."""
    candidate = _candidate(pack)
    with _pdf(_source(pack, candidate)) as doc:
        if not 1 <= number <= doc.page_count:
            raise ValueError(f"page number out of range: {number}")
        return _annotation(pack, doc[number - 1], candidate)[1]


def _reviewer(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError("reviewer must be a nonblank personal identifier")
    return unicodedata.normalize("NFKC", value.strip()).casefold()


def approve(pack: Path, page: int, reviewer: str, reviewed_digest: str) -> Path:
    """Record a human's explicit sign-off on the reviewed page digest."""
    identity = _reviewer(reviewer)
    if digest(pack, page) != reviewed_digest:
        raise ValueError(f"page {page}: approval digest differs from current annotation")
    record = {"page": page, "reviewer": reviewer.strip(), "kind": "human", "digest": reviewed_digest}
    path = pack / "approvals" / f"{page}-{_hash(identity.encode('utf-8'))}.json"
    with path.open("xb") as stream:
        stream.write(_json(record) + b"\n")
    return path


def _reviewed(pack: Path) -> tuple[dict, bytes, list[dict]]:
    candidate = _candidate(pack)
    data = _source(pack, candidate)
    reviewed = []
    approvals = defaultdict(set)
    with _pdf(data) as doc:
        for path in (pack / "approvals").glob("*.json"):
            record = _read(path)
            if (
                not isinstance(record, dict)
                or set(record) != {"page", "reviewer", "kind", "digest"}
                or type(record["page"]) is not int
                or not 1 <= record["page"] <= doc.page_count
                or record["kind"] != "human"
                or not isinstance(record["digest"], str)
            ):
                raise ValueError(f"invalid human approval record: {path.name}")
            approvals[record["page"]].add((_reviewer(record["reviewer"]), record["digest"]))

        for page in doc:
            number = page.number + 1
            annotation, expected = _annotation(pack, page, candidate)
            identities = approvals[number]
            if any(saved != expected for _, saved in identities):
                raise ValueError(f"page {number}: stale approvals")
            if len(identities) < 2:
                raise ValueError(f"page {number}: two distinct human approvals are required")
            reviewed.append(annotation)
    if all(page["status"] == "no-text" for page in reviewed):
        raise ValueError("document has no scorable transcription")
    return candidate, data, reviewed


def validate(pack: Path) -> int:
    """Verify coverage, integrity and human approvals."""
    return len(_reviewed(pack)[2])


def promote(pack: Path, out: Path) -> Path:
    """Build a registry corpus containing the approved PDF and reference."""
    candidate, data, pages = _reviewed(pack)
    identifier = candidate["id"]
    source = f"pdfs/{identifier}.pdf"
    reference = f"references/{identifier}.txt"
    fields = ("id", "type", "languages", "scripts", "direction", "multilingual",
              "publisher", "licence", "sha256", "provenance", "features")
    row = {field: candidate[field] for field in fields}
    row.update(source=source, reference=reference, tier="reviewed")
    truth = defaultdict(list)
    for page in pages:
        for region in page["regions"]:
            if region["kind"] in {"heading", "caption"} and "text" in region:
                truth[region["kind"] + "s"].append(region["text"])
    if truth:
        row["truth"] = dict(truth)
    with _target(out) as temp:
        stage = Path(temp)
        (stage / "pdfs").mkdir()
        (stage / "references").mkdir()
        (stage / source).write_bytes(data)
        text = "\n\n".join(
            page["transcription"].strip() for page in pages if page["status"] == "text"
        ) + "\n"
        (stage / reference).write_bytes(text.encode("utf-8"))
        _write(stage / "manifest.jsonl", row)
        load_manifest(stage / "manifest.jsonl")
        stage.rename(out)
    return out / "manifest.jsonl"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("prepare", help="render and initialize a review pack")
    init.add_argument("catalog", type=Path)
    init.add_argument("--id", required=True)
    init.add_argument("--pdf", type=Path, required=True)
    init.add_argument("--out", type=Path, required=True)
    for name in ("digest", "approve", "validate", "promote"):
        command = commands.add_parser(name)
        command.add_argument("pack", type=Path)
        if name in {"digest", "approve"}:
            command.add_argument("--page", type=int, required=True)
        if name == "approve":
            command.add_argument("--reviewer", required=True)
            command.add_argument("--digest", required=True)
        if name == "promote":
            command.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            result = prepare(args.catalog, args.id, args.pdf, args.out)
        elif args.command == "digest":
            result = digest(args.pack, args.page)
        elif args.command == "approve":
            result = approve(args.pack, args.page, args.reviewer, args.digest)
        elif args.command == "promote":
            result = promote(args.pack, args.out)
        else:
            result = validate(args.pack)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    print(result)


if __name__ == "__main__":
    main()
