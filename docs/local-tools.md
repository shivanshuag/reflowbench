# Local conversion tracks

Calibre 9.18.0 and Vermicell 1053a24 produce EPUB directly. Run them with
their ordinary local command lines. On the pilot extension, reuse the pinned
EPUBs or refusals from the 25-document pilot where available.

The extraction track measures selectable text and its order using eight PDF
engines and a single EPUB writer. It carries no figures, table markup, inferred
headings, links or accessibility equivalents. The engines use their ordinary
text extraction defaults and run without OCR. The writer retains nonblank
lines in extraction order, escapes markup syntax and removes characters XML 1.0
cannot encode. Empty extraction produces a readable EPUB with no body text.

| Engine | Pilot version | Extraction interface |
| --- | --- | --- |
| Poppler | 24.02.0, Ubuntu 1ubuntu9.11 | `pdftotext -enc UTF-8` |
| MuPDF | PyMuPDF 2.3 | `Page.get_text("text")` |
| pdfminer.six | 20260107 | `high_level.extract_text` |
| pypdf | 7.4.2 | `PageObject.extract_text` |
| PDFium | pypdfium2 5.16.0, PDFium 161.0.8216.0 | `PdfTextPage.get_text_bounded` |
| Apache PDFBox | 2.0.29 | `org.apache.pdfbox.tools.ExtractText` |
| PDF.js | 6.5.438 | `getTextContent`, using its end-of-line markers |
| CAM::PDF | 1.60 | `getpdftext`, including its built-in transliteration, with invalid UTF-8 sequences decoded as U+FFFD |

The adapter takes an engine slug, a PDF path and an EPUB path. For example,
using the standard conversion runner from a reflowbench checkout:

```sh
python -m pip install pypdf==7.4.2 pdfminer.six==20260107 pypdfium2==5.16.0 PyMuPDF==2.3
reflowbench run corpus/manifest.jsonl --out work/pdfminer --name pdfminer --version 20260107 \
  -- python /absolute/path/to/reflowbench/scripts/local_tools.py pdfminer '{input}' '{output}'
```

The external adapters use `RB_PDFTOTEXT` to override the default executable,
`RB_PDFBOX_CLASSPATH` for the PDFBox tools, core, FontBox and Commons Logging
JARs, `RB_PDFJS_MODULE` as the installed `pdfjs-dist` package directory, and
`RB_CAM_PDF_SCRIPT` as the path to `getpdftext`. Put Node.js, Java and Perl on
`PATH` for those adapters. Install fonts, CMaps and other engine resources
locally before starting conversion. The extraction commands receive the source
PDF alone. The reference and editorial annotations enter only when scoring.
