# Effective-reference scoring on the five-document rerun

[The report](effective5.json) scores the same freshly generated EPUB against both the earlier semantic graph and the graph reconstructed from the sealed [element review](element-review.md). The cohort contains five documents and three converters. Fourteen of the fifteen attempts returned EPUBs. Vermicell refused the bilingual SBC document, so its scores are unassessed.

Replay verifies the element review lock and reconstructs the effective graphs. It compares every fresh matrix source digest with the historical frozen matrix and validates the converter ledger, PDF identity, and artifact hash. The report records the graph and artifact digests alongside each score.

- **Semantic** measures note markup and placement, headings, navigation, and order. The effective graph discharges the PLOS source-location deferrals. These scores still inherit the scope of the semantic graph and its order edges.
- **Content** reports strict and licensed text occurrence counts by severity. Aligned character error is conditional on successful span assignment. The report gives matched and eligible character and unit counts so coverage can be read alongside error.
- **Objects** separate math, tables, figures, and crossrefs. Crossrefs are scored using the graph's destination keys and the pinned overlay's relations. Objective math evidence comes from fresh EPUB-to-JATS comparisons by source ID. A visual review can contribute only when the EPUB and PDF hashes match and its mapping identifies a single unchanged object and captions. Each axis reports assessed and unassessed counts, including scopes where the scorer has insufficient evidence.
- **Inline math placement** uses corrected prose or caption offsets and table-cell coordinates to test for a uniquely identified output span. Exact notation or structure counts in that span are separate from the JATS assessment. Legacy offsets without validated ends are unassessed. All 27 paired synthetic and corrected-reference controls passed.

## Text and semantic results

Matched character error divides edits by matched reference characters. Character coverage divides matched by eligible reference characters. The common four-document row uses the sums of those counts. Each cell gives matched CER / character coverage.

| Document | Calibre | PyMuPDF | Vermicell |
| --- | ---: | ---: | ---: |
| civic-qld-banana | 0.00% / 30.17% | 0.03% / 86.36% | 0.00% / 52.80% |
| civic-wmde-cc-guide | 0.17% / 100.00% | 0.00% / 100.00% | 0.55% / 98.88% |
| hal-licenses-slides-fr | 0.06% / 96.96% | 0.25% / 92.64% | 0.00% / 84.59% |
| plos-one-0337884 | 1.92% / 81.53% | 1.61% / 87.58% | 0.86% / 93.80% |
| sbc-0087-ar-en | 0.14% / 71.16% | 0.00% / 76.00% | Refused |
| **Common four pooled** | 0.72% / 88.62% | 0.53% / 94.51% | 0.62% / 93.48% |

The common four documents have the following semantic counts. The typed round-trip denominator counts EPUB note markers, while the other note columns use reference obligations.

| Converter | Heading labels | TOC label and target pairs | Selectable note text | Full typed note body text | Internal typed round trips |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibre | 0/30 | 0/30 | 9/9 | 0/9 | 0 eligible |
| PyMuPDF | 0/30 | 0/30 | 9/9 | 0/9 | 0 eligible |
| Vermicell | 13/30 | 13/30 | 1/9 | 1/9 | 7/7 |

All eight German guide note texts were selectable in Calibre and PyMuPDF. Vermicell recorded seven internally valid typed round trips for that document and zero complete reference note bodies. The [score report](effective5.json) includes the remaining per-document semantic counts.

## Effect of the reference changes

Numeric semantic, text, crossref and JATS math scores stayed the same on the fixed EPUBs. Those checks use inherited text, structure and identifiers. The reference changes affected inline placement evidence, PLOS semantic scope status, and eligibility to carry forward prior object evidence. In particular, 18 Vermicell figure and table mappings from two documents were excluded after changes to their reference objects or captions.

The original PLOS graph supported zero of the 218 inline-placement assessments for each converter. The effective graph supports the following counts. Positioned spans can contain the wrong notation or offer too little evidence to assess it.

| Converter | Placement pass / fail / unassessed | Notation coverage pass / fail / unassessed | Structure pass / fail / unassessed |
| --- | ---: | ---: | ---: |
| Calibre | 10 / 0 / 208 | 5 / 5 / 208 | 5 / 5 / 208 |
| PyMuPDF | 4 / 0 / 214 | 2 / 2 / 214 | 1 / 3 / 214 |
| Vermicell | 83 / 2 / 133 | 47 / 17 / 154 | 47 / 17 / 154 |
Vermicell had 30 passes and 2 failures among the 136 table-local spans. The other 104 table spans were unassessed. All three converters had 25 unassessed caption spans. The JSON report gives the paragraph, caption, and table denominators separately.

The overall pilot is exploratory. Scoped element decisions and inherited limitations are included per document. See the [converter rerun](fresh5.md), [browser results](fresh-render5.json), [scorer controls](reflow-controls.md), and [challenge cases](fresh-challenges.md).

```sh
python -m scripts.effective_pilot --matrix-sha256 1220789b24282bcd85e05596aa942a0cf5d3bdd504da864490df7b88cf6dace8 --out docs/effective5.json
```
