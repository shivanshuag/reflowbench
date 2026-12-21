# Five-document source recheck

This round tested individual reference elements against the original PDF and,
where available, structured publisher material. It built on the frozen
[five-document layer pilot](layers5.md). The earlier blind layer review mapped
146 of 646 reference elements. That count measures overlap with the blind
inventory. The counts below measure checks against original sources. This
round did not rescore converter output.

| Corpus ID | Text and structure records | Figures | Formulas |
| --- | ---: | ---: | ---: |
| civic-wmde-cc-guide | 130 | 1 | 0 |
| hal-licenses-slides-fr | 26 | 1 | 0 |
| civic-qld-banana | 44 | 14 | 0 |
| plos-one-0337884 | 128 | 7 | 241 |
| sbc-0087-ar-en | 42 | 12 | 0 |
| Total | 370 | 35 | 241 |

Initial source observations were recorded and hashed before comparison with
the existing graphs. Targeted follow-ups added geometry refinements, JATS
tables, supplemental renders, and decisions after comparison began. Reviewers
used the same Sol model and independently grounded their observations in the
original sources. This evidence check carries no human certification. The text
review used PDF glyph spans and original renders,
publisher JATS text and table structure, and publisher spread text. Of the
370 text and structure records, 154 matched after NFC normalization and
whitespace folding. Another 194 required broader normalization, and 22
have content or structural evidence without established orthography. The
review confirmed 367 records and corrected three footnote bounds. In the
PLOS article, it supplied bounded source regions for 115 non-math nodes
that previously used whole-page boxes, including three spanning two pages.

The math review matched publisher JATS occurrences to PDF glyphs, then
checked their prose context or table cells. It replaced 241 whole-page
formula boxes with bounded locations. Independent adjudication accepted 177
of the proposed boxes and revised 64. It confirmed 16 changed non-table
offsets and verified 136 cell-local spans. Box bounds identify printed
locations at the recorded precision.

Visual inspection initially recorded 15 confirmations, 18 proposed
accessible-equivalent corrections and two source conflicts. Final
adjudication accepted 29 of the 35 proposed equivalents and revised six.
The effective references retain both chart conflicts, with values treated
as estimates from the printed charts. The HAL metadata decision records
publisher, visible, and file metadata claims with their respective
provenance. The review leaves graph completeness, reading order, and
relations outside its scope.

The [public report](elements5.json) records counts and scope decisions by
document. The [element review guide](element-review.md) describes the pinned
inputs, effective overlay, and replay procedure.
