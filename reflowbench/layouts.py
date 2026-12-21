"""Generate original layout stress fixtures and deliberately damaged EPUBs."""

import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from .fixtures import _epub_body, _reference, _typst_text, _write_epub


_COLUMNS = ["Site", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_SITES = ["Alder", "Birch", "Cedar", "Elm", "Fir", "Hazel", "Larch", "Maple"]
_TABLE = [_COLUMNS] + [
    [site] + [f"{30 + site_index * 7 + (month * 13 + site_index) % 29} mm" for month in range(12)]
    for site_index, site in enumerate(_SITES)
]
_TABLE_CAPTION = "Table 1. Monthly rain gauge readings"
_CAPTIONS = [f"Figure {number}. {site} trial readings" for number, site in enumerate(_SITES, 1)]
_BARS = [(4, 7, 3), (7, 2, 5), (2, 4, 8), (6, 2, 4), (3, 8, 6), (5, 6, 2), (8, 5, 3), (3, 6, 7)]
_EAST = (
    "East archive. The registrar catalogued maps of the upper valley.",
    "Several maps trace the old road from Alder Ford to a mill beside the eastern ridge.",
)
_WEST = (
    "West archive. The conservator examined glass negatives from the coastal survey.",
    "A plate taken at low tide shows three workboats moored behind the western breakwater.",
)


def _typst_chart(heights):
    bars = ", ".join(f'rect(width: 12pt, height: {height * 5}pt, fill: blue)' for height in heights)
    return f"align(bottom, stack(dir: ltr, spacing: 4pt, {bars}))"


def _figure_body(captions):
    figures = []
    for caption in captions:
        index = _CAPTIONS.index(caption)
        heights = _BARS[index]
        bars = "".join(
            f'<rect x="{column * 16}" y="{40 - height * 5}" width="12" height="{height * 5}" fill="#3759ad"/>'
            for column, height in enumerate(heights)
        )
        figures.append(
            '<figure><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 44 40" width="110" height="100">'
            f'<title>Three-bar chart for {_SITES[index]}</title>{bars}</svg>'
            f'<figcaption>{escape(caption)}</figcaption></figure>'
        )
    return "\n".join(figures)


def _with_figures(path, temporary, case, captions):
    # Reuse the shared EPUB package and navigation, replacing the body with figure markup.
    _write_epub(temporary, case)
    blocks = case[-1]
    supplied_body = _epub_body(blocks)
    chart_body = _epub_body(blocks[:1]) + "\n" + _figure_body(captions)
    with ZipFile(temporary) as original, ZipFile(path, "w") as output:
        for entry in original.infolist():
            data = original.read(entry)
            if entry.filename == "content.xhtml":
                data = data.decode("utf-8").replace(supplied_body, chart_body).encode("utf-8")
            elif entry.filename == "book.opf":
                data = data.replace(b'media-type="application/xhtml+xml"/>', b'media-type="application/xhtml+xml" properties="svg"/>', 1)
            output.writestr(entry, data)


def _make_profiles():
    title = "Twelve months across eight rain gauges"
    table = [("title", title), ("caption", _TABLE_CAPTION), ("table", _TABLE)]
    table_mutation = table[:2] + [("table", [row[:6] + row[7:] for row in _TABLE])]
    cells = ", ".join(_typst_text(cell).removeprefix("#") for row in _TABLE for cell in row)
    table_source = (
        '#set page(paper: "a4", flipped: true, margin: 30pt)\n'
        f'= {title}\n{_typst_text(_TABLE_CAPTION)}\n'
        f'#table(columns: (68pt, {", ".join(["1fr"] * 12)}), inset: 6pt, {cells})'
    )
    yield "wide-table", ("wide-tables",), table_source, table, table_mutation, {
        "tables": [_TABLE], "captions": [_TABLE_CAPTION],
    }

    title = "Eight measurement figures"
    gallery = [("title", title)] + [("paragraph", caption) for caption in _CAPTIONS]
    figures = ",\n".join(
        f'figure(block(height: 55pt, {_typst_chart(heights)}), caption: [{caption}], supplement: none, numbering: none)'
        for heights, caption in zip(_BARS, _CAPTIONS, strict=True)
    )
    figure_source = (
        '#set page(paper: "a4", margin: 38pt)\n'
        f'= {title}\n#grid(columns: (1fr, 1fr), column-gutter: 16pt, row-gutter: 10pt, {figures})'
    )
    yield "figure-gallery", ("multiple-figures-per-page",), figure_source, gallery, gallery[:4] + gallery[5:], {
        "captions": _CAPTIONS,
    }

    title = "Independent archive notes"
    reading_order = [("title", title), ("columns", (*_EAST, *_WEST))]
    interleaved = [("title", title), ("columns", (_EAST[0], _WEST[0], _EAST[1], _WEST[1]))]
    articles = [f'[{" #parbreak() ".join(_typst_text(p) for p in article)}]' for article in (_EAST, _WEST)]
    reading_source = (
        '#set page(paper: "a4", margin: 55pt)\n'
        f'= {title}\n#grid(columns: (1fr, 1fr), column-gutter: 18pt, {", ".join(articles)})'
    )
    yield "independent-articles", ("reading-order-ambiguity",), reading_source, reading_order, interleaved, {
        "passages": [*_EAST, *_WEST],
        "alternate_reading_orders": [[*_WEST, *_EAST]],
    }


def generate(out: Path) -> Path:
    """Write three fixture profiles with source PDFs, text and paired EPUBs."""
    try:
        import typst
    except ImportError as exc:
        raise RuntimeError("Install the fixtures extra to generate layout profiles") from exc

    out = Path(out)
    for directory in ("pdfs", "references", "reference-epubs", "mutated-epubs"):
        (out / directory).mkdir(parents=True, exist_ok=True)
    rows = []
    with TemporaryDirectory() as work:
        temporary = Path(work) / "package.epub"
        for identifier, features, source, reference, mutation, truth in _make_profiles():
            pdf_path = f"pdfs/{identifier}.pdf"
            ref_path = f"references/{identifier}.txt"
            pdf = typst.compile(source.encode("utf-8"), ignore_system_fonts=True, timestamp=1767225600)
            (out / pdf_path).write_bytes(pdf)
            (out / ref_path).write_text(_reference(reference), encoding="utf-8")
            for folder, blocks in (("reference-epubs", reference), ("mutated-epubs", mutation)):
                path = out / folder / f"{identifier}.epub"
                case = identifier, "layout", ("en",), ("Latn",), "ltr", features, blocks
                if identifier == "figure-gallery":
                    _with_figures(path, temporary, case, [value for _, value in blocks[1:]])
                else:
                    _write_epub(path, case)
            title = reference[0][1]
            rows.append({
                "id": identifier, "type": "layout", "languages": ["en"], "scripts": ["Latn"],
                "direction": "ltr", "multilingual": False, "publisher": "ReflowBench",
                "licence": "Apache-2.0", "source": pdf_path, "sha256": sha256(pdf).hexdigest(),
                "reference": ref_path, "tier": "synthetic", "features": features,
                "truth": {"headings": [title], "nav": [title], **truth},
            })
    manifest = out / "manifest.jsonl"
    manifest.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    print(generate(parser.parse_args().out))


if __name__ == "__main__":
    main()
