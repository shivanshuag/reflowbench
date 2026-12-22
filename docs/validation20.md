# Validation outside the five development documents

The [selection](validation20-selection.json) includes 20 previously evaluated documents from the [50-document pilot](pilot50.md). They cover 131 pages, 14 languages and 18 publishers. This replay checks compatibility with reviewed editorial references. The [prospective test](prospective20.md) uses different PDFs that were held out of development.

## What readers could recover

| Tool | Selectable books | Empty books | Refusals | Complete text units | Changed | Uncertain | No EPUB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Calibre | 19 | 1 | 0 | 929 | 44 | 469 | 0 |
| PyMuPDF with shared EPUB writer | 19 | 1 | 0 | 1,118 | 20 | 304 | 0 |
| Vermicell | 16 | 0 | 4 | 868 | 41 | 403 | 130 |

The 1,442 units are editorial passages of varying lengths. Missing selectable text can still appear in a picture. Each refusal stays visible alongside the passages we could measure. The Finnish leaflet yielded two empty text streams and a refusal. Vermicell also declined three bilingual books.

In the 16 documents with output from all tools, 980 units could be aligned across all three. On those same 165,149 reference characters, the alignment found 2,092 edits for Calibre, 1,568 for PyMuPDF and 1,174 for Vermicell. Out of 52,998 comparable pairs, their order was reversed 122, 209 and 361 times respectively. The shared subset omits unmatched text, which makes it unsuitable as a score for the whole collection.

## A check on paragraph flow

Only 16 plain paragraphs in one paper could be independently matched to both the publisher's paragraph boundaries and the reviewed reference. Calibre and PyMuPDF split eight each. Vermicell kept all 16 together. None of the three merged or reversed these paragraphs. This sample is too small to generalize to other document types.

All 60 archived outcomes and historical text measurements were checked against the earlier matrix. The [machine-readable report](validation20.json) also lists unavailable measurements. The older references lack the detailed object and relocation rules of the development five. No screen measurements were borrowed from other EPUBs.

## Replay

With the original source packs, publisher evidence and converter artifacts described in the [pilot](pilot50.md), run the following from the checkout. The output path must be new.

```sh
python -m scripts.validation20 --out work/validation20-repeat.json
cmp work/validation20-repeat.json docs/validation20.json
```
