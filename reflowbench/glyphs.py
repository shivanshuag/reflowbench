"""Generate deterministic PDF cases for text-layer recovery."""

import argparse
import codecs
from hashlib import sha256
import json
from pathlib import Path


LINES = (
    "Harbor survey",
    "Blue markers show the channel across the bay.",
    "Report each marker once, in the order shown.",
)
CASES = (
    ("glyph-control", ("correct-to-unicode",)),
    ("glyph-missing-map", ("missing-to-unicode",)),
    ("glyph-conflicting-map", ("conflicting-to-unicode",)),
    ("glyph-duplicate-layer", ("invisible-text", "duplicate-text")),
)


def _stream(payload: bytes) -> bytes:
    return b"<< /Length %d >>\nstream\n" % len(payload) + payload + b"\nendstream"


def _cmap(conflicting: bool) -> bytes:
    chars = sorted(set("".join(LINES)))
    mapping = []
    for char in chars:
        target = codecs.encode(char, "rot_13") if conflicting else char
        mapping.append(f"<{ord(char):02X}> <{ord(target):04X}>")
    commands = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /ReflowBench def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<00> <FF>",
        "endcodespacerange",
        f"{len(mapping)} beginbfchar",
        *mapping,
        "endbfchar",
        "endcmap",
        "CMapName currentdict /CMap defineresource pop",
        "end",
        "end",
    ]
    return _stream("\n".join(commands).encode("ascii"))


def _text_layer(render_mode: int) -> bytes:
    commands = []
    for y, size, line in zip((156, 121, 101), (22, 12, 12), LINES):
        text = line.encode("ascii").hex()
        commands.append(
            f"BT /F1 {size} Tf {render_mode} Tr 34 {y} Td <{text}> Tj ET"
        )
    return "\n".join(commands).encode("ascii")


def _pdf(identifier: str) -> bytes:
    has_map = identifier != "glyph-missing-map"
    font = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding"
    if has_map:
        font += b" /ToUnicode 6 0 R"
    font += b" >>"
    text = _text_layer(0)
    if identifier == "glyph-duplicate-layer":
        text += b"\n" + _text_layer(3)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 340 200] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        font,
        _stream(text),
    ]
    if has_map:
        objects.append(_cmap(identifier == "glyph-conflicting-map"))

    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(b"%d 0 obj\n" % number + obj + b"\nendobj\n")
    xref = len(output)
    output.extend(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        output.extend(b"%010d 00000 n \n" % offset)
    output.extend(
        b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, xref)
    )
    return bytes(output)


def generate(out: Path) -> Path:
    """Write the source PDFs, shared reference and registry manifest."""
    (out / "pdfs").mkdir(parents=True, exist_ok=True)
    (out / "references").mkdir(exist_ok=True)
    reference = "references/harbor-survey.txt"
    (out / reference).write_bytes(("\n".join(LINES) + "\n").encode("utf-8"))
    rows = []
    for identifier, features in CASES:
        pdf = _pdf(identifier)
        source = f"pdfs/{identifier}.pdf"
        (out / source).write_bytes(pdf)
        rows.append({
            "id": identifier,
            "type": "glyph-challenge",
            "group": "harbor-survey",
            "languages": ["en"],
            "scripts": ["Latn"],
            "direction": "ltr",
            "multilingual": False,
            "publisher": "ReflowBench",
            "licence": "Apache-2.0",
            "source": source,
            "sha256": sha256(pdf).hexdigest(),
            "reference": reference,
            "tier": "synthetic",
            "features": list(features),
            "truth": {"headings": [LINES[0]]},
        })
    manifest = out / "manifest.jsonl"
    manifest.write_bytes("".join(json.dumps(row) + "\n" for row in rows).encode("utf-8"))
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="suite output directory")
    args = parser.parse_args()
    print(generate(args.out))


if __name__ == "__main__":
    main()
