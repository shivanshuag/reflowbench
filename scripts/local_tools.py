"""Package default local PDF text extraction as deterministic EPUB 3."""

import argparse
from hashlib import file_digest
from html import escape
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

ENGINES = ("poppler", "pymupdf", "pdfminer", "pypdf", "pdfium", "pdfbox", "pdfjs", "cam-pdf")
# XML 1.0 disallows these characters even when they are valid Unicode.
INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _command(args, *, errors="strict"):
    output = subprocess.run(args, check=True, stdout=subprocess.PIPE).stdout
    return output.decode("utf-8", errors=errors)


def extract(engine, source):
    if engine == "pymupdf":
        import pymupdf

        with pymupdf.open(source) as pdf:
            return "\f".join(page.get_text("text") for page in pdf)
    if engine == "pdfminer":
        from pdfminer.high_level import extract_text

        return extract_text(str(source))
    if engine == "pypdf":
        from pypdf import PdfReader

        with source.open("rb") as handle:
            return "\f".join(page.extract_text() for page in PdfReader(handle).pages)
    if engine == "pdfium":
        import pypdfium2

        with pypdfium2.PdfDocument(source) as pdf:
            pages = []
            for page in pdf:
                try:
                    text_page = page.get_textpage()
                    try:
                        pages.append(text_page.get_text_bounded())
                    finally:
                        text_page.close()
                finally:
                    page.close()
            return "\f".join(pages)
    if engine == "poppler":
        return _command([os.environ.get("RB_PDFTOTEXT", "pdftotext"), "-enc", "UTF-8", source, "-"])
    if engine == "pdfbox":
        return _command(["java", "-cp", os.environ["RB_PDFBOX_CLASSPATH"], "org.apache.pdfbox.tools.ExtractText",
                         "-encoding", "UTF-8", "-console", source])
    if engine == "pdfjs":
        return _command(["node", Path(__file__).with_suffix(".mjs"), os.environ["RB_PDFJS_MODULE"], source])
    if engine == "cam-pdf":
        return _command(["perl", os.environ["RB_CAM_PDF_SCRIPT"], source], errors="replace")
    raise ValueError(f"unknown engine {engine}")


def write_epub(destination, content, source_hash, engine):
    title = "Extracted PDF text"
    body = "\n".join(
        f"<p>{escape(line)}</p>"
        for line in INVALID_XML.sub("", content.replace("\f", "\n")).splitlines()
        if line.strip()
    )
    files = {
        "META-INF/container.xml": """<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"
 version="1.0"><rootfiles><rootfile full-path="book.opf"
 media-type="application/oebps-package+xml"/></rootfiles></container>""",
        "book.opf": f"""<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="id">urn:reflowbench:{engine}:{source_hash}</dc:identifier>
<dc:title>{title}</dc:title><dc:language>und</dc:language>
<meta property="dcterms:modified">2026-01-01T00:00:00Z</meta>
</metadata><manifest>
<item id="text" href="text.xhtml" media-type="application/xhtml+xml"/>
<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
</manifest><spine><itemref idref="text"/></spine></package>""",
        "text.xhtml": f"""<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="und">
<head><title>{title}</title></head><body dir="auto">{body}</body></html>""",
        "nav.xhtml": f"""<html xmlns="http://www.w3.org/1999/xhtml"
 xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="und"><head><title>{title}</title></head>
<body><nav epub:type="toc"><ol><li><a href="text.xhtml">{title}</a></li></ol></nav></body></html>""",
    }
    with TemporaryDirectory(dir=destination.parent) as scratch:
        staged = Path(scratch) / "output.epub"
        with ZipFile(staged, "w") as archive:
            archive.writestr(ZipInfo("mimetype"), b"application/epub+zip", compress_type=ZIP_STORED)
            for name, document in files.items():
                archive.writestr(ZipInfo(name), document.encode("utf-8"), compress_type=ZIP_DEFLATED)
        staged.replace(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=ENGINES)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.input.open("rb") as handle:
        source_hash = file_digest(handle, "sha256").hexdigest()
    write_epub(args.output, extract(args.engine, args.input), source_hash, args.engine)


if __name__ == "__main__":
    main()
