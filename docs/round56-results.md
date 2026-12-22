# Round 56 transfer results

Vermicell led on revised prose when each PDF had equal weight. PyMuPDF led
when each passage had equal weight. Vermicell led on paragraph flow and
joint inline math under both weights. These results describe a [purposeful
challenge set](round56.md) of stories, research papers and full books.
ReflowBench and Vermicell share a maintainer.

Calibre 9.18.0 and PyMuPDF 2.3 with the shared EPUB writer returned EPUBs
for all 25 PDFs. Vermicell revision `1053a24` returned 23. It refused the
Arabic–English and Bengali–English LIDA editions, reporting problems with
their PDF text mappings. Both attempts are recorded in the strict report.
The text comparisons below use the 23 PDFs all three converters returned.
[Strict report](round56-strict.json)

## What happened across all 25 attempts?

All 3,258 eligible prose passages count in this view. A refusal leaves
passages unavailable. It earns no passes and stays separate from an EPUB
that returned damaged text. For the equal-document column, divide each
PDF's passes by its eligible passages, then average those 25 fractions.
The pooled column divides total passes by 3,258.

| Revised prose | Passed | Failed | Unknown | Unavailable | Equal document | Pooled |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Calibre | 2,826 | 36 | 396 | 0 | 70.40% | 86.74% |
| PyMuPDF | 3,113 | 2 | 143 | 0 | 82.45% | 95.55% |
| Vermicell | 2,874 | 84 | 266 | 34 | 83.87% | 88.21% |

Including the two refused editions narrows Vermicell's equal-document
lead over PyMuPDF from 5.89 to 1.42 percentage points. The two editions
contain no eligible inline formulas. This retrospective breakdown uses
the [frozen per-document records](round56-paired.json). The
[fair comparison protocol](reassessment-protocol.md#fair-comparisons-after-round-56)
sets expectations for subsequent runs.

## Prose, paragraph flow and inline math on the 23 shared PDFs

The equal-document rate averages each eligible PDF's pass rate. The pooled
rate divides all passes by all eligible passages or formulas. Both include
unknown verdicts in the denominator and exclude PDFs with zero eligible
items for that check. In each cell, the equal-document rate comes first.
[Weighting report](round56-weights.json)

| Check | Eligible PDFs | Items | Calibre | PyMuPDF | Vermicell |
| --- | ---: | ---: | ---: | ---: | ---: |
| Strict prose | 23 | 3,224 | 72.02% / 85.70% | 72.79% / 92.80% | 91.00% / 87.47% |
| Revised prose | 23 | 3,224 | 72.17% / 87.13% | 85.27% / 96.03% | 91.17% / 89.14% |
| Strict paragraph flow | 23 | 3,224 | 39.32% / 51.15% | 25.45% / 31.20% | 91.68% / 76.49% |
| Strict joint inline math | 7 | 370 | 7.63% / 10.00% | 12.87% / 16.49% | 62.38% / 72.16% |
| Revised joint inline math | 7 | 370 | 7.63% / 10.00% | 13.40% / 17.03% | 62.38% / 72.16% |

The strict scores use the frozen baseline. The revised checks re-examine
the same EPUBs for additional evidence of preservation or damage. Revised
prose added 204 passes across the three converters. It also found 12 cases
of interleaved text and two cases of spacing inside words among previously
unknown passages. For joint inline math, the revision resolved six PyMuPDF
unknowns into two passes and four failures. The joint check requires
coverage, placement and structure. [Paired replay](round56-paired.json)

Paragraph flow uses the strict report. It checks block splits, merges and
order. A passage may remain selectable and in order across multiple line
blocks and still fail the flow check. PyMuPDF had 2,203 detected splits
and a pooled flow pass rate of 31.20%, alongside 96.03% for revised prose.
[Strict report](round56-strict.json)

The four books contribute 2,802 of the 3,224 shared prose passages. The French
engineering statistics textbook contributes 1,378 by itself, or 42.7% of
the pool. On that textbook, the revised prose rates were 79.25% for Calibre,
95.94% for PyMuPDF and 79.10% for Vermicell. On the other 22 PDFs, the pooled
rates were 93.01%, 96.10% and 96.64%, respectively. Vermicell passed strict
flow on 65.02% of the textbook's passages and 85.05% elsewhere. The textbook
accounts for 342 of its 383 flow unknowns. In two examples from the textbook,
selectable source paragraphs appear only inside table images in Vermicell's
EPUB. [Paired replay](round56-paired.json) · [VM-058](vermicell-findings.md#boxed-examples-become-table-images)

## Tables and figures

The article audit covered JATS body tables and figures. PDF caption and
row evidence supported a comparison for 28 of 47 article tables. The book
audit used PDF row evidence for 146 of 193 tables in the four HTML
companions, where the markup includes both data and layout tables. That
leaves 19 article tables and 47 book tables uncovered. An additional JATS
table outside the article body was outside the inventory used here.
[Article audit](round56-articles.json) · [Book audit](round56-books.json)

| Table outcome | Article tables | Book tables |
| --- | ---: | ---: |
| Calibre, no native table found | 28 | 146 |
| PyMuPDF, no native table found | 28 | 146 |
| Vermicell, native structure match | 3 | 2 |
| Vermicell, native structure mismatch | 1 | 59 |
| Vermicell, native structure requires review | 0 | 1 |
| Vermicell, paired by ordered rows | 4 | 0 |
| Vermicell, native mapping unresolved | 19 | 82 |
| Vermicell, no native table found | 1 | 2 |

The ordered-row diagnostic paired four of Vermicell's 23 previously
unresolved article tables. It checks exact rows and numeric cells as
evidence for pairing. A pairing can still have broken headers or other
structural defects. For book tables, Calibre had selectable row witnesses
for 130 PDF-attested tables and PyMuPDF for all 146 even though the audit
found zero native tables in those outputs. Row text can survive when the
grid is flattened. [Article alignment](round56-alignment.json) ·
[Book audit](round56-books.json)

The article audit proposed PDF crops for 65 of 80 tagged figures. It
abstained on the other 15. The HTML book companions supplied zero figure
tags, and the figure audit excluded illustrations outside the tagged
inventory, including story art. For each proposed crop, the diagnostic
searched standalone EPUB rasters. Exact raster evidence verifies image
content within that scope. Caption association, placement, accessibility
and rendered omission need separate evidence. [Article audit](round56-articles.json) ·
[Book audit](round56-books.json)

| Figure outcome among 65 proposed crops | Calibre | PyMuPDF | Vermicell |
| --- | ---: | ---: | ---: |
| Exact embedded raster | 17 | 0 | 1 |
| Requires visual review | 47 | 0 | 35 |
| No plausible standalone raster found | 1 | 65 | 29 |

## Blinded model review

The sample drew one case from each nonempty prose or math verdict transition
and table or figure status group. Two model reviewers examined all 22 draws
using source pages and sanitized EPUB content with converter labels and
machine verdicts hidden. One reviewed text and math, and the other reviewed
tables and figures. Seventeen groups were empty. The cases span 13
publisher labels and include eight with multicolumn evidence, eight with no
multicolumn evidence and six from books. All 22 have Latin-script evidence
and six also have Greek. Every draw came from a paper or full book, leaving
story editions and the other scripts outside the review sample.
[Paired sample](round56-paired.json) · [Review labels and reasons](round56-review.json)

The text reviewer agreed with all nine revised prose or math verdicts
where the machine reached a decision, five preserved and four damaged.
The reviewer labeled both machine unknowns damaged. One paragraph was
rasterized as part of an example, and a white bullet replaced an angle's
degree sign. [Review labels and reasons](round56-review.json)

The object reviewer found the Taste Pathway table visually intact. The book
audit found a change in row grouping and three data cells promoted to
header cells, altering the markup's meaning. In another sample, the
reviewer found all 16 rows of a table whose mapping remained unresolved.
In an ordered-row pairing, the reviewer found intact numeric cells with the
Training and Testing headings detached from their column groups.
[Review labels and reasons](round56-review.json) · [Book audit](round56-books.json)

The reviewer found all six panels of Figure 4 in the social learning paper.
The EPUB raster also included a sidebar and page number, and the search
found no plausible match for the source crop. Another figure's photos
survived while their caption appeared under an adjacent table.
[Review labels and reasons](round56-review.json) · [Article audit](round56-articles.json)

The object review used neutral formatting. Reader-specific rendering and
styling were outside scope, and conversion patterns could still give away a
tool. The sample covers verdict and status groups and cannot estimate the
accuracy of the full reports. [Review labels and reasons](round56-review.json)

## Reproduce the weights

From the repository root, use the [pinned environment](round56.md#rebuild-the-references)
and an existing output directory in `OUT`. Set the output filename to
a fresh path.

```sh
python -m scripts.score_weights \
  --paired docs/round56-paired.json \
  --archive docs/round56-strict.json \
  --output "$OUT/round56-weights.json"
cmp docs/round56-weights.json "$OUT/round56-weights.json"
```
