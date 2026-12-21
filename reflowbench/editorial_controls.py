"""Generate an authored, synthetic editorial regression control."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from .fixtures import _write_epub


HEADER = "Reservoir notebook"
FOOTER = "Waterworks demonstration copy"
TITLE = "Survey log"
REQUIRED = "Keep the sluice closed."
COVERED = "Withdrawn reading 99"
VISIBLE = "Reading 14"
PAGES = (
    (
        ("header-1", HEADER, "exclude", "running header"),
        ("title", TITLE, "retain", None),
        ("label", HEADER, "retain", None),
        ("body-1", "The plate above identifies the engraved notebook label.", "retain", None),
        ("body-2", "The east channel is 27 metres long.", "retain", None),
        ("footer-1", FOOTER, "exclude", "running footer"),
        ("folio-1", "103", "exclude", "page folio"),
    ),
    (
        ("header-2", HEADER, "exclude", "running header"),
        ("hidden", COVERED, "exclude", "covered by an opaque white correction"),
        ("reading", VISIBLE, "retain", None),
        ("body-3", REQUIRED, "retain", None),
        ("body-4", "Valve 17 serves the lower basin.", "retain", None),
        ("footer-2", FOOTER, "exclude", "running footer"),
        ("folio-2", "104", "exclude", "page folio"),
    ),
)


def generate(out: Path, *, collision: bool = False) -> None:
    """Write the PDF, raw reference, editorial annotations, and paired EPUBs."""
    import pymupdf

    out.mkdir(parents=True, exist_ok=True)
    elements, lines, clean, damaged = [], [], [], []
    offset = 0
    with pymupdf.open() as pdf:
        for page_number, rows in enumerate(PAGES, start=1):
            page = pdf.new_page(width=432, height=288)
            body_y = 72
            for identifier, line, disposition, reason in rows:
                if identifier == "label" and not collision:
                    line = "East channel notebook"
                x = 36
                if identifier.startswith("header-"):
                    y = 30
                elif identifier.startswith("footer-"):
                    y = 259
                elif identifier.startswith("folio-"):
                    x, y = 378, 259
                else:
                    y = body_y
                    if identifier != "hidden":
                        body_y += 24
                page.insert_text((x, y), line, fontname="helv", fontsize=12)
                if identifier == "hidden":
                    page.draw_rect(pymupdf.Rect(x - 1, y - 14, 166, y + 4), color=None,
                                   fill=(1, 1, 1))
                width = pymupdf.get_text_length(line, fontname="helv", fontsize=12)
                bbox = [x / page.rect.width, (y - 14) / page.rect.height,
                        (x + width) / page.rect.width, (y + 4) / page.rect.height]
                end = offset + len(line) + 1
                element = {"id": identifier, "start": offset, "end": end,
                           "disposition": disposition, "page": page_number, "bbox": bbox}
                if reason:
                    element["reason"] = reason
                elements.append(element)
                lines.append(line + "\n")
                offset = end
                if identifier == "title":
                    continue
                if disposition == "retain":
                    clean.append(("p", line))
                if identifier != "body-3":
                    damaged.append(("p", line))
        pdf.save(out / "source.pdf", no_new_id=True, deflate=True)

    reference = "".join(lines).encode("utf-8")
    (out / "reference.txt").write_bytes(reference)
    plan = {"version": 1, "tier": "synthetic", "source_sha256": sha256(reference).hexdigest(),
            "pdf_sha256": sha256((out / "source.pdf").read_bytes()).hexdigest(),
            "elements": elements}
    (out / "annotations.json").write_bytes((json.dumps(plan, indent=2) + "\n").encode("utf-8"))
    # Place the title at its raw source position in the damaged rendition and
    # at the start of the editorial rendition. The EPUB writer uses the first
    # block for package title metadata.
    for label, blocks in (("clean", clean), ("damaged", damaged)):
        if label == "damaged":
            blocks.insert(1, ("title", TITLE))
        else:
            blocks.insert(0, ("title", TITLE))
        _write_epub(out / f"{label}.epub", (label, None, ["en"], None, "ltr", None, blocks))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--collision", action="store_true",
                        help="Reuse the running header as a meaningful body label")
    args = parser.parse_args()
    generate(args.out, collision=args.collision)


if __name__ == "__main__":
    main()
