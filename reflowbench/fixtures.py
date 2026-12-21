"""Build the original, synthetic ReflowBench corpus and EPUB controls."""

import argparse
import hashlib
from html import escape
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

_FONT_ROOT = Path("/usr/share/fonts/truetype")
_FONT_FILES = (
    "noto/NotoSans-Regular.ttf",
    "noto/NotoSans-Bold.ttf",
    "noto/NotoSansArabic-Regular.ttf",
    "noto/NotoSansDevanagari-Regular.ttf",
    "droid/DroidSansFallbackFull.ttf",
)
_TABLE = (
    ("Station", "Volume (L)", "Temperature (°C)"),
    ("Alder", "17.2", "8.1"),
    ("Birch", "12.7", "10.4"),
    ("Cedar", "20.3", "7.6"),
)
_EXPRESSION = "F = m × a"
_CAPTION = "Table 1. Morning readings at the three stations."
_COLUMNS = (
    "First, inspect the glass gauge. Record the starting mark before opening the valve.",
    "Next, collect a sample from the left outlet. Label the bottle with the current time.",
    "Then, rinse the right outlet. Wait until the water clears before taking a second sample.",
    "Finally, close the valve. Compare the two labels before filing the log.",
)

_NESTED_TABLE = (
    (("North bay", "Readings"), ("South bay", "Offline")),
    0, 1, (("Depth", "12"), ("Width", "18")), 1,
)
_SPANNED_TABLE = (
    (("Reservoir", "Calibration"), ("Backup",), ("Control", "Ready")),
    0, 1, (("Probe", "Offset"), ("Delta", "3"), ("Kappa", "7")), 2,
)
_MATRIX_CELLS = (("a", "i", "j"), ("b", "i", "k"), ("c", "p", "j"), ("d", "p", "k"))
_MATRIX_TEXT = "Record (aij bik cpj dpk)T beside the reversed index pair Bki and the normalizer Zpq."
_MATRIX_BASE = "(aij bik cpj dpk)"
_TRANSPOSE = "T"


# Blocks contain authored content in reading order. The reference text, typeset
# PDF, and EPUB each encode those blocks separately.
_CASES = (
    ("latin-accents", "prose", ("fr",), ("Latn",), "ltr", ("diacritics", "ligatures"), (
        ("title", "Carnet de la rivière"),
        ("p", "À l’aube, Zoë a relevé le niveau de l’eau près de l’île."),
        ("p", "Le pêcheur a posé son café sur une boîte, puis a vérifié le coefficient de marée."),
    )),
    ("arabic-english", "prose", ("ar", "en"), ("Arab", "Latn"), "mixed", ("bidi", "mixed-scripts"), (
        ("title", "سجل المرصد"),
        ("ar", "وصل الفريق إلى المحطة عند الفجر، وسجّل القراءة الأولى."),
        ("bidi", ("قارن الفني قراءة", "Sensor A-17", "بقراءة المحطة الشمالية.")),
        ("en", "Repeat the measurement at 08:45 and record the result."),
    )),
    ("persian-numerals", "notice", ("fa",), ("Arab",), "rtl", ("rtl", "persian-digits"), (
        ("title", "برنامهٔ آبیاری باغ"),
        ("p", "شیر اصلی را ساعت ۰۶:۳۰ باز کنید و فشار آب را بررسی کنید."),
        ("p", "پس از ۲۵ دقیقه، شیر دوم را ببندید و شمارهٔ مخزن را بنویسید."),
    )),
    ("devanagari-notice", "notice", ("hi",), ("Deva",), "ltr", ("conjuncts", "combining-marks"), (
        ("title", "पुस्तकालय की सूचना"),
        ("p", "कृपया खिड़की के पास रखी पुस्तकों को सूखी मेज़ पर रखें।"),
        ("p", "प्रत्येक शुक्रवार को पुस्तकालय शाम छह बजे बंद होता है।"),
    )),
    ("cjk-notice", "notice", ("zh-Hans",), ("Hans",), "ltr", ("cjk", "line-wrap"), (
        ("title", "温室值班记录"),
        ("p", "早晨检查东侧窗户，确认通风口没有被遮挡。"),
        ("p", "如果温度超过二十八度，请打开北门并记录时间。傍晚交班前，核对水箱刻度和湿度计读数。"),
    )),
    ("force-equation", "technical", ("en",), ("Latn",), "ltr", ("display-math", "symbols"), (
        ("title", "Calibrating a Force Gauge"),
        ("p", "Use the cart’s mass and measured acceleration to calculate the force."),
        ("math", _EXPRESSION),
        ("p", "Repeat the trial with a 2.5 kg cart and compare the two readings."),
    )),
    ("station-table", "report", ("en",), ("Latn",), "ltr", ("table", "caption", "decimal-values"), (
        ("title", "Water Sampling Log"),
        ("p", "Each row reports one sample collected before sunrise."),
        ("caption", _CAPTION),
        ("table", _TABLE),
        ("p", "The last column shows the water temperature at collection."),
    )),
    ("heading-structure", "instructions", ("en",), ("Latn",), "ltr", ("headings", "navigation"), (
        ("title", "Preparing a Seed Tray"),
        ("p", "Fill the tray with soil and leave a finger’s width below the rim."),
        ("p", "Water the soil before placing one seed in each marked square."),
    )),
    ("raised-units", "technical", ("en",), ("Latn",), "ltr", ("superscripts", "units"), (
        ("title", "Measuring Area and Volume"),
        ("sup", ("Report the surface in m", "2", " and the volume in m", "3", ".")),
    )),
    ("two-column", "instructions", ("en",), ("Latn",), "ltr", ("multiple-columns", "reading-order"), (
        ("title", "Paired Samples"),
        ("columns", _COLUMNS),
    )),
    ("nested-bay-table", "report", ("en",), ("Latn",), "ltr", ("nested-table",), (
        ("title", "Bay Inspection"),
        ("nested-table", _NESTED_TABLE),
    )),
    ("nested-spanned-table", "report", ("en",), ("Latn",), "ltr", ("nested-table", "row-span"), (
        ("title", "Reservoir Calibration"),
        ("nested-table", _SPANNED_TABLE),
    )),
    ("inline-matrix-transpose", "technical", ("en",), ("Latn",), "ltr", (
        "inline-math", "matrix", "superscripts", "subscripts",
    ), (
        ("title", "Index Transformation"),
        ("matrix", _MATRIX_TEXT),
    )),
)


def _reference(blocks):
    parts = []
    for kind, value in blocks:
        if kind == "table":
            parts.extend("\t".join(row) for row in value)
        elif kind == "nested-table":
            parent, row_index, column_index, rows, _ = value
            for index, row in enumerate(parent):
                for column, cell in enumerate(row):
                    parts.append(cell)
                    if (index, column) == (row_index, column_index):
                        parts.extend("\t".join(inner) for inner in rows)
        elif kind == "columns":
            parts.extend(value)
        elif kind == "bidi":
            parts.append(" ".join(value))
        elif kind == "sup":
            parts.append("".join(value))
        else:
            parts.append(value)
    return "\n".join(parts) + "\n"


def _truth(blocks):
    result = {"headings": [blocks[0][1]], "nav": [blocks[0][1]]}
    for kind, value in blocks:
        if kind == "math":
            result["expressions"] = [value]
        elif kind == "sup":
            result["superscripts"] = [value[1], value[3]]
        elif kind == "caption":
            result["captions"] = [value]
        elif kind == "table":
            result["tables"] = [value]
        elif kind == "nested-table":
            parent, row, column, rows, _ = value
            result["nested_tables"] = [{"parent": parent, "row": row, "column": column, "rows": rows}]
        elif kind == "matrix":
            result["expressions"] = [_MATRIX_BASE + _TRANSPOSE]
            result["math_superscripts"] = [{"base": _MATRIX_BASE, "exponent": _TRANSPOSE}]
        elif kind == "columns":
            result["passages"] = value
    return result


def _typst_text(value):
    return "#text(" + json.dumps(value, ensure_ascii=False) + ")"


def _typst_nested_table(value):
    parent, row_index, column_index, rows, rowspan = value
    inner_cells = ", ".join(f"[{_typst_text(cell)}]" for row in rows for cell in row)
    inner = f"#table(columns: (1fr, 1fr), inset: 3pt, {inner_cells})"
    cells = []
    for index, row in enumerate(parent):
        for column, cell in enumerate(row):
            label = _typst_text(cell)
            if (index, column) == (row_index, column_index):
                cells.append(f"table.cell(rowspan: {rowspan})[{label} #v(3pt) {inner}]")
            else:
                cells.append(f"[{label}]")
    return "#table(columns: (1fr, 2fr), " + ", ".join(cells) + ")"


def _typst_matrix():
    a, b, c, d = (f"{symbol}_({index}_{inner})" for symbol, index, inner in _MATRIX_CELLS)
    return (
        f"Record $mat({a}, {b}; {c}, {d})^upright(T)$ beside the reversed "
        "index pair $B_(k_i)$ and the normalizer $Z_(p_q)$."
    )


def _pdf_source(case):
    _, _, languages, _, _, _, blocks = case
    language = languages[0].split("-")[0]
    font = {
        "ar": "Noto Sans Arabic", "fa": "Noto Sans Arabic",
        "hi": "Noto Sans Devanagari", "zh": "Droid Sans Fallback",
    }.get(language, "Noto Sans")
    direction = "rtl" if case[4] in {"rtl", "mixed"} else "ltr"
    # A narrow CJK measure ensures the continuous text wraps without spaces.
    page_width = "92mm" if language == "zh" else "155mm"
    lines = [
        f"#set page(width: {page_width}, height: 100mm, margin: 15mm)",
        f'#set text(font: "{font}", lang: "{language}", dir: {direction}, size: 11pt, fallback: false)',
        "#set par(spacing: 1em)",
    ]
    for kind, value in blocks:
        if kind == "title":
            lines.append("= " + _typst_text(value))
        elif kind == "en":
            lines.append(f'#block[#set align(left)\n#set text(font: "Noto Sans", lang: "en", dir: ltr)\n{_typst_text(value)}]')
        elif kind == "bidi":
            # Language and font style change on the embedded LTR run only.
            before, english, after = value
            lines.append(
                f'{_typst_text(before)} '
                f'#text(font: "Noto Sans", lang: "en", dir: ltr, {json.dumps(english)}) '
                f'{_typst_text(after)}'
            )
        elif kind == "math":
            lines.append("$ upright(F) = upright(m) times upright(a) $")
        elif kind == "sup":
            first, squared, middle, cubed, last = value
            lines.append(
                f"{_typst_text(first)}#super[{squared}]{_typst_text(middle)}"
                f"#super[{cubed}]{_typst_text(last)}"
            )
        elif kind == "table":
            header, *rows = value
            cells = ", ".join(f"[{_typst_text(cell)}]" for cell in header)
            body = ", ".join(f"[{_typst_text(cell)}]" for row in rows for cell in row)
            lines.append(f"#table(columns: (1fr, 1fr, 1.4fr), table.header({cells}), {body})")
        elif kind == "nested-table":
            lines.append(_typst_nested_table(value))
        elif kind == "matrix":
            lines.append(_typst_matrix())
        elif kind == "columns":
            left = "\n\n".join(_typst_text(paragraph) for paragraph in value[:2])
            right = "\n\n".join(_typst_text(paragraph) for paragraph in value[2:])
            lines.append(f"#columns(2, gutter: 8mm)[{left}\n\n#colbreak()\n{right}]")
        else:
            lines.append(_typst_text(value))
    return "\n\n".join(lines).encode("utf-8")


def _mutate(identifier, blocks):
    content = list(blocks)
    if identifier == "latin-accents":
        content[1] = ("p", "A l’aube, Zoe a releve le niveau de l’eau pres de l’ile.")
    elif identifier == "arabic-english":
        kind, (before, english, after) = content[2]
        content[2] = (kind, (after, english, before))
    elif identifier == "persian-numerals":
        kind, paragraph = content[1]
        content[1] = (kind, paragraph.replace("۰۶:۳۰", "۰۶:۰۳"))
    elif identifier == "devanagari-notice":
        kind, paragraph = content[2]
        content[2] = (kind, paragraph.replace("प्रत्येक", "पत्यक"))
    elif identifier == "cjk-notice":
        kind, paragraph = content[2]
        content[2] = (kind, paragraph.replace("二十八", "二十"))
    elif identifier == "force-equation":
        content[2] = ("math", _EXPRESSION.replace("×", "÷"))
    elif identifier == "station-table":
        header, alder, birch, cedar = _TABLE
        content[3] = ("table", (header, (alder[0], birch[1], alder[2]),
                                (birch[0], alder[1], birch[2]), cedar))
    elif identifier == "heading-structure":
        content[0] = ("demoted-title", content[0][1])
    elif identifier == "raised-units":
        _, (first, squared, middle, cubed, last) = content[1]
        content[1] = ("sup", (first, cubed, middle, squared, last))
    elif identifier == "two-column":
        content[1] = ("columns", (_COLUMNS[0], _COLUMNS[2], _COLUMNS[1], _COLUMNS[3]))
    elif identifier in {"nested-bay-table", "nested-spanned-table", "inline-matrix-transpose"}:
        kind, value = content[1]
        content[1] = (f"flat-{kind}", value)
    return content


def _epub_nested_table(value, flat):
    parent, row_index, column_index, rows, rowspan = value
    if flat:
        grid = "<div>" + "".join(
            "<div>" + "".join(f"<div>{escape(cell)}</div>" for cell in row) + "</div>"
            for row in rows
        ) + "</div>"
    else:
        grid = "<table>" + "".join(
            "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>"
            for row in rows
        ) + "</table>"
    outer = ["<table>"]
    for index, row in enumerate(parent):
        outer.append("<tr>")
        for column, cell in enumerate(row):
            if (index, column) == (row_index, column_index):
                outer.append(f'<td rowspan="{rowspan}">{escape(cell)}{grid}</td>')
            else:
                outer.append(f"<td>{escape(cell)}</td>")
        outer.append("</tr>")
    outer.append("</table>")
    return "".join(outer)


def _epub_matrix(flat):
    def indexed(symbol, index, inner):
        return f"<msub><mi>{symbol}</mi><msub><mi>{index}</mi><mi>{inner}</mi></msub></msub>"

    a, b, c, d = (indexed(*entry) for entry in _MATRIX_CELLS)
    matrix = (
        '<mrow><mo>(</mo><mtable>'
        f'<mtr><mtd>{a}</mtd> <mtd>{b}</mtd></mtr> '
        f'<mtr><mtd>{c}</mtd> <mtd>{d}</mtd></mtr>'
        '</mtable><mo>)</mo></mrow>'
    )
    tag = "mrow" if flat else "msup"
    return (
        '<p>Record <math xmlns="http://www.w3.org/1998/Math/MathML">'
        f'<{tag}>{matrix}<mi mathvariant="normal">T</mi></{tag}></math> beside the reversed index pair '
        f'<math xmlns="http://www.w3.org/1998/Math/MathML">{indexed("B", "k", "i")}</math>'
        f' and the normalizer <math xmlns="http://www.w3.org/1998/Math/MathML">{indexed("Z", "p", "q")}</math>.</p>'
    )


def _epub_body(blocks):
    parts = []
    for kind, value in blocks:
        if kind in {"title", "demoted-title"}:
            tag = "p" if kind == "demoted-title" else "h1"
            parts.append(f'<{tag} id="title">{escape(value)}</{tag}>')
        elif kind == "bidi":
            before, english, after = map(escape, value)
            parts.append(f'<p dir="rtl">{before} <bdi dir="ltr" xml:lang="en">{english}</bdi> {after}</p>')
        elif kind == "math":
            force, equals, mass, operator, acceleration = value.split()
            parts.append(
                '<p><math xmlns="http://www.w3.org/1998/Math/MathML" display="block">'
                f'<mi>{force}</mi> <mo>{equals}</mo> <mi>{mass}</mi> <mo>{operator}</mo> '
                f'<mi>{acceleration}</mi></math></p>'
            )
        elif kind == "sup":
            first, squared, middle, cubed, last = map(escape, value)
            parts.append(f"<p>{first}<sup>{squared}</sup>{middle}<sup>{cubed}</sup>{last}</p>")
        elif kind == "caption":
            # The following table supplies the enclosing element.
            parts.append(f"<table><caption>{escape(value)}</caption>")
        elif kind == "table":
            header, *rows = value
            cells = "".join(f'<th scope="col">{escape(cell)}</th>' for cell in header)
            parts.append(f"<thead><tr>{cells}</tr></thead><tbody>")
            for row in rows:
                cells = "".join(f"<td>{escape(cell)}</td>" for cell in row)
                parts.append(f"<tr>{cells}</tr>")
            parts.append("</tbody></table>")
        elif kind in {"nested-table", "flat-nested-table"}:
            parts.append(_epub_nested_table(value, flat=kind == "flat-nested-table"))
        elif kind in {"matrix", "flat-matrix"}:
            parts.append(_epub_matrix(flat=kind == "flat-matrix"))
        elif kind == "columns":
            parts.extend(f"<p>{escape(paragraph)}</p>" for paragraph in value)
        else:
            attributes = {"ar": ' dir="rtl"', "en": ' dir="ltr" xml:lang="en"'}.get(kind, "")
            parts.append(f"<p{attributes}>{escape(value)}</p>")
    return "\n".join(parts)


def _write_epub(path, case, mutated=False):
    identifier, _, languages, _, direction, _, blocks = case
    title = escape(blocks[0][1])
    language = languages[0]
    direction = "rtl" if direction == "mixed" else direction
    label = "mutated" if mutated else "reference"
    properties = ' properties="mathml"' if any(k in {"math", "matrix"} for k, _ in blocks) else ""
    package_languages = "".join(f"<dc:language>{lang}</dc:language>" for lang in languages)
    content = _mutate(identifier, blocks) if mutated else blocks
    files = {
        "META-INF/container.xml": """
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>""",
        "book.opf": f"""
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">urn:reflowbench:0.1:{identifier}:{label}</dc:identifier>
    <dc:title>{title}</dc:title>{package_languages}
    <meta property="dcterms:modified">2026-01-01T00:00:00Z</meta>
  </metadata>
  <manifest>
    <item id="content" href="content.xhtml" media-type="application/xhtml+xml"{properties}/>
    <item id="toc" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
  </manifest>
  <spine><itemref idref="content"/></spine>
</package>""",
        "content.xhtml": f"""
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{language}" lang="{language}" dir="{direction}">
<head><title>{title}</title></head>
<body>{_epub_body(content)}</body>
</html>""",
        "nav.xhtml": f"""
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"
      xml:lang="{language}" lang="{language}" dir="{direction}">
<head><title>{title}</title></head>
<body><nav epub:type="toc"><ol><li><a href="content.xhtml#title">{title}</a></li></ol></nav></body>
</html>""",
    }
    # Explicit metadata keeps member order, timestamps, and permissions fixed.
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(ZipInfo("mimetype"), b"application/epub+zip", compress_type=ZIP_STORED)
        for name, content in files.items():
            archive.writestr(ZipInfo(name), content.strip().encode("utf-8"), compress_type=ZIP_DEFLATED)


def generate(out: Path, font_root: Path = _FONT_ROOT) -> Path:
    """Build the fixtures and return the path to their JSONL manifest."""
    try:
        import typst
    except ImportError as exc:
        raise RuntimeError("Install the fixture dependency typst==0.15.2") from exc
    missing = [str(font_root / name) for name in _FONT_FILES if not (font_root / name).is_file()]
    if missing:
        raise RuntimeError(f"Missing fixture fonts: {', '.join(missing)}")

    out = Path(out)
    with TemporaryDirectory() as font_dir:
        for name in _FONT_FILES:
            source = font_root / name
            copyfile(source, Path(font_dir) / source.name)
        rows = []
        for directory in ("pdfs", "references", "reference-epubs", "mutated-epubs"):
            (out / directory).mkdir(parents=True, exist_ok=True)
        for case in _CASES:
            identifier, kind, languages, scripts, direction, features, blocks = case
            source = f"pdfs/{identifier}.pdf"
            reference = f"references/{identifier}.txt"
            pdf = typst.compile(
                _pdf_source(case), font_paths=[font_dir], ignore_system_fonts=True,
                timestamp=1767225600,
            )
            (out / source).write_bytes(pdf)
            (out / reference).write_bytes(_reference(blocks).encode("utf-8"))
            _write_epub(out / "reference-epubs" / f"{identifier}.epub", case)
            _write_epub(out / "mutated-epubs" / f"{identifier}.epub", case, mutated=True)
            rows.append({
                "id": identifier, "type": kind, "languages": languages, "scripts": scripts,
                "direction": direction, "multilingual": len(languages) > 1,
                "publisher": "ReflowBench", "licence": "Apache-2.0",
                "source": source, "sha256": hashlib.sha256(pdf).hexdigest(), "reference": reference,
                "tier": "synthetic", "features": features, "truth": _truth(blocks),
            })
    manifest = out / "manifest.jsonl"
    manifest.write_bytes("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode("utf-8"))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--font-root", type=Path, default=_FONT_ROOT)
    args = parser.parse_args()
    try:
        path = generate(args.out, args.font_root)
    except RuntimeError as exc:
        parser.exit(1, f"{exc}\n")
    print(path)


if __name__ == "__main__":
    main()
