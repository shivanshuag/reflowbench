# PDF glyph and text-layer challenges

Generate the suite and validate its registry manifest with:

```sh
python -m reflowbench.glyphs --out /tmp/reflowbench-glyphs
python -m reflowbench.registry validate /tmp/reflowbench-glyphs/manifest.jsonl
```

All four single-page PDFs draw the same original passage with the PDF standard Helvetica font. The generator embeds no font file. The shared reference is authored UTF-8 text, and its expected heading is recorded in the manifest.

| Case | PDF mechanism | Expected recovery |
| --- | --- | --- |
| `glyph-control` | The font has a correct ToUnicode CMap. | Preserve the heading and both body lines. |
| `glyph-missing-map` | The font dictionary omits ToUnicode and retains WinAnsiEncoding. | Recover the same text through the standard encoding. |
| `glyph-conflicting-map` | The ToUnicode CMap assigns letters to different Unicode values while leaving the rendering encoding intact. | Recover the displayed text. This case can use the known standard glyph encoding or compare the extracted text to a rendered recognition pass. |
| `glyph-duplicate-layer` | A second set of identical text-showing commands uses rendering mode 3, invisible, at the same positions. | Keep one copy of the visible text in reading order. |

PyMuPDF rendered identical page pixels for all four cases. Its default extraction recovered the control and missing-map cases, returned the substituted letters from the conflicting map, and emitted both copies of the duplicate layer. This suite uses simple Latin text and a standard encoding. It does not exercise unavailable private fonts, custom glyph shapes, ligature recovery, OCR accuracy, or useful invisible text on scanned pages. A real document may have legitimate invisible text, so duplication requires evidence such as repeated content with overlapping geometry.

## Catalog examples

Page numbers refer to physical PDF pages. In the [papers catalog](../corpus/catalog/papers.jsonl), page 27 of `ejde-2024-50` uses a Type 1 ArialMT subset with no ToUnicode entry. Page 2 of `plos-one-0354246` uses a Type 1 CMEX10 subset with no ToUnicode entry. PyMuPDF reported those fonts in both the page resources and the text traces. A missing entry alone does not establish that extraction fails. Character encoding and glyph names can provide alternatives.
