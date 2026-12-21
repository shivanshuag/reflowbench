# 50-document reflow pilot

Independent model reviewers checked normalized reference text and reading order
for 50 PDFs covering 396 pages, 21 languages and 32 publishers. The review
tracked source identity, reported rights metadata, captions, visual obligations
and accessibility intent. Some visual and accessibility judgments were
withheld. The review provides no certification of publication rights,
individual glyphs, EPUB accessibility or human gold annotations. Ten additional
bilingual Storybooks Canada PDFs with distinct titles outside the catalog were
reserved as an unseen holdout. Their downloads and hashes were checked and they
were left unconverted.

The native EPUB track used Calibre 9.18.0 and Vermicell 1053a24. Both reused
their original 25 outputs or refusal records and ran fresh on the additional
25 PDFs. Eight extraction engines used a shared EPUB writer in a separate
track. The 400 extraction runs and 50 new native runs used frozen inputs.
The combined frozen manifest SHA-256 is
`739a5e3c47a893773be93c95142a9560b954cc44f4aa0d0ab173f80735aec238`.

## How to read the results

Character error rate (CER) counts edits per reference character. Ordered CER
uses exact edit distances to the full editorial target, with a refusal, failure
or empty output counted as full deletion. The separate historical editorial
report uses upper bounds on long cases for three Calibre outputs and one
Vermicell output.

Read matched CER alongside character coverage, the fraction of eligible
reference characters aligned to selectable text. Table rows and display
formulas routed to separate evidence are excluded from this coverage
denominator. A match can be unresolved when text is split, altered, repeated
or missing. Reading-order inversions count reversed pairs of independently
identifiable anchors within each document. Shared-anchor comparisons restrict
the comparison to the same passages. Exact duplicate and exclusion counters
flag extra occurrences and excluded text. Short matches may be coincidental
and altered text can escape both counters.

Returned means an EPUB with selectable body text. An empty EPUB has no selectable body text and can contain images. The shared EPUB cohort includes empty EPUBs. A dash marks a rate with no eligible characters.

Across 50 PDFs, Calibre aligned 71.70% of eligible characters and Vermicell aligned 88.18%. On shared text, Calibre had 1.23% CER and 384 inversions, while Vermicell had 0.80% CER and 955 inversions across the same 111,702 anchor pairs.

## Native EPUB

Outcomes across all 50 inputs

| Tool | Returned | Empty | Refused | Error | Timeout |
| --- | --- | --- | --- | --- | --- |
| Calibre | 49 | 1 | 0 | 0 | 0 |
| Vermicell | 38 | 0 | 12 | 0 | 0 |

Text scores across all 50 inputs

| Tool | Ordered CER | Character coverage | Matched CER | Order inversions | Duplicate chars | Excluded chars |
| --- | --- | --- | --- | --- | --- | --- |
| Calibre | 26.39% (188,810/715,362) | 71.70% (468,137/652,886) | 1.41% (6,622/468,137) | 428/122,991 | 1,656 | 5,666 |
| Vermicell | 18.72% (133,936/715,362) | 88.18% (575,697/652,886) | 1.01% (5,809/575,697) | 1,531/166,903 | 380 | 122 |

Shared anchors on 38 inputs with EPUBs from every tool in this track. 2,301 matched units and 442,254 characters

| Tool | Shared CER | Shared inversions |
| --- | --- | --- |
| Calibre | 1.23% (5,419/442,254) | 384/111,702 |
| Vermicell | 0.80% (3,534/442,254) | 955/111,702 |

## Extraction with a shared EPUB writer

Empty outputs occurred with every extraction engine. CAM::PDF had four errors and PDFBox had one. The shared-anchor set for this track covers only text matched by all eight engines. The matrix also records the larger pairwise intersections.

Outcomes across all 50 inputs

| Tool | Returned | Empty | Refused | Error | Timeout |
| --- | --- | --- | --- | --- | --- |
| CAM::PDF | 39 | 7 | 0 | 4 | 0 |
| PDFBox | 48 | 1 | 0 | 1 | 0 |
| PDFium | 49 | 1 | 0 | 0 | 0 |
| PDF.js | 49 | 1 | 0 | 0 | 0 |
| pdfminer | 49 | 1 | 0 | 0 | 0 |
| Poppler | 49 | 1 | 0 | 0 | 0 |
| PyMuPDF | 49 | 1 | 0 | 0 | 0 |
| pypdf | 49 | 1 | 0 | 0 | 0 |

Text scores across all 50 inputs

| Tool | Ordered CER | Character coverage | Matched CER | Order inversions | Duplicate chars | Excluded chars |
| --- | --- | --- | --- | --- | --- | --- |
| CAM::PDF | 72.94% (521,755/715,362) | 26.58% (173,538/652,886) | 2.74% (4,752/173,538) | 294/19,590 | 264 | 2,204 |
| PDFBox | 18.22% (130,322/715,362) | 89.00% (581,062/652,886) | 1.07% (6,239/581,062) | 1,212/170,908 | 2,160 | 13,783 |
| PDFium | 16.69% (119,360/715,362) | 89.18% (582,227/652,886) | 0.88% (5,104/582,227) | 1,154/177,514 | 2,353 | 14,133 |
| PDF.js | 16.95% (121,277/715,362) | 89.44% (583,941/652,886) | 1.07% (6,222/583,941) | 1,160/177,781 | 2,144 | 12,373 |
| pdfminer | 20.42% (146,077/715,362) | 85.74% (559,792/652,886) | 1.81% (10,142/559,792) | 634/166,296 | 2,380 | 11,441 |
| Poppler | 17.10% (122,350/715,362) | 88.70% (579,097/652,886) | 1.03% (5,967/579,097) | 715/166,829 | 2,128 | 12,497 |
| PyMuPDF | 16.09% (115,086/715,362) | 90.02% (587,748/652,886) | 1.03% (6,030/587,748) | 1,157/179,251 | 2,317 | 14,336 |
| pypdf | 18.66% (133,492/715,362) | 87.92% (574,031/652,886) | 1.18% (6,761/574,031) | 1,170/152,456 | 2,247 | 13,747 |

Shared anchors on 46 inputs with EPUBs from every tool in this track. 589 matched units and 168,741 characters

| Tool | Shared CER | Shared inversions |
| --- | --- | --- |
| CAM::PDF | 2.77% (4,674/168,741) | 197/17,038 |
| PDFBox | 0.11% (182/168,741) | 197/17,038 |
| PDFium | 0.07% (125/168,741) | 197/17,038 |
| PDF.js | 0.12% (203/168,741) | 197/17,038 |
| pdfminer | 1.56% (2,625/168,741) | 120/17,038 |
| Poppler | 0.19% (316/168,741) | 117/17,038 |
| PyMuPDF | 0.10% (174/168,741) | 197/17,038 |
| pypdf | 0.27% (460/168,741) | 197/17,038 |

## Scorer replay on the original 25 PDFs

The same 25 frozen references and conversion records were scored twice. All previously matched units remained matched. Shared units rose from 492 to 498 and shared anchor pairs from 10,266 to 10,344. A whitespace-tolerant pass lifted Vermicell from 37 to 122 matched units out of 126 in the Japanese corpus paper. Repeated text without independent anchors was excluded from order comparisons.

| Tool | Before units | After units | Before character coverage | After character coverage |
| --- | --- | --- | --- | --- |
| Calibre | 651 | 666 | 60.81% | 61.80% |
| Vermicell | 685 | 776 | 83.61% | 87.74% |

## Unresolved math checks

The five-article JATS cohort contains 1,384 formulas. Only one article has pinned rendered reviews. The other four use limited automatic matching. Each percentage below is unresolved and uses all formulas of that type as its denominator.

| Tool | Formula type | Formulas | Coverage | Meaning | Selectable text | Structure | Visual fidelity |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Calibre | Display | 295 | 92.20% (272/295) | 99.66% (294/295) | 100.00% (295/295) | 92.20% (272/295) | 92.20% (272/295) |
| Calibre | Inline | 1089 | 97.25% (1,059/1,089) | 99.82% (1,087/1,089) | 93.20% (1,015/1,089) | 97.15% (1,058/1,089) | 99.82% (1,087/1,089) |
| Vermicell | Display | 295 | 92.20% (272/295) | 92.20% (272/295) | 86.10% (254/295) | 92.20% (272/295) | 92.20% (272/295) |
| Vermicell | Inline | 1089 | 90.27% (983/1,089) | 99.82% (1,087/1,089) | 86.23% (939/1,089) | 90.17% (982/1,089) | 99.82% (1,087/1,089) |

## Evidence and scope

Public data contain counts and provenance hashes. Local evidence packs,
transcriptions, PDF crops, EPUBs and detailed alignment records stay in the
workspace. The text measures give limited evidence about rendering or
assistive-technology behavior. Raster matches and the earlier 25-document
visual review provide different evidence. Each track has its own output
conditions and supports comparisons on individual measures.

- [50-document matrix](matrix50.json)
- [Content alignment for the native EPUBs](content50.json)
- [Editorial verification and historical ordered CER](verified50.json)
- [Math results](math50.json) and [math cohort method](math-cohort.md)
- [Matrix method and replay command](matrix-run.md)
- [Tool and shared writer setup](local-tools.md)
- [Vermicell diagnostics](vermicell-findings.md)
- [25-document raster diagnostics](raster25.md)
