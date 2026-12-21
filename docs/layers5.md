# Five-document layer pilot

The [integrated JSON](layers5.json) binds scores and artifact statuses to the frozen
[six-layer reference](layer-reference.md) and the [50-document matrix](matrix50.json).
This local pilot compares specific obligations and observations. It gives no ranking.

| Document ID | Pages | Node policies | Independently mapped nodes | Source discrepancies | Relations | Blind accept / reject / defer | Blocked layer categories |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| civic-qld-banana | 1 | 58 | 36 | 1 | 31 | 13 / 2 / 2 | accessibility, figures |
| civic-wmde-cc-guide | 12 | 131 | 34 | 13 | 44 | 16 / 0 / 0 | — |
| hal-licenses-slides-fr | 1 | 27 | 20 | 2 | 7 | 14 / 0 / 1 | metadata |
| plos-one-0337884 | 12 | 376 | 30 | 24 | 337 | 16 / 0 / 2 | accessibility, math |
| sbc-0087-ar-en | 10 | 54 | 26 | 17 | 20 | 14 / 0 / 0 | — |

The policy count inventories frozen graph nodes. Mapped nodes are distinct nodes cited
by accepted blind items after adjudication. An item can map to several nodes, several
items can map to one node, and page coverage does not establish independent checking of
every element. Disagreements below compare category statuses. They do not capture every
difference in the reviewers’ inventories.

PLOS also inherits four semantic uncertainties. Its semantic scores and object diagnostics
remain exploratory or provisional. HAL’s metadata, Queensland’s figures and accessibility,
and PLOS’s math and accessibility are blocked in the layer reference.

## Category completeness

V means verified, A means reviewed as inapplicable, and B means blocked. The JSON
retains the author, blind and final statuses, dispositions and policy severity counts.

### civic-qld-banana

- V — text, order, repetition, visibility, crossrefs, typography, lists, navigation, headings, language, metadata, reflow, special
- A — math, tables, notes
- B — figures, accessibility
- Author–blind status disagreements — math, tables, figures, crossrefs, accessibility

### civic-wmde-cc-guide

- V — text, order, repetition, visibility, figures, crossrefs, typography, lists, navigation, notes, headings, language, accessibility, metadata, reflow, special
- A — math, tables
- Author–blind status disagreements — none

### hal-licenses-slides-fr

- V — text, order, repetition, visibility, tables, figures, crossrefs, typography, lists, navigation, headings, language, accessibility, reflow, special
- A — math, notes
- B — metadata
- Author–blind status disagreements — tables, figures, crossrefs, accessibility, metadata

### plos-one-0337884

- V — text, order, repetition, visibility, tables, figures, crossrefs, typography, lists, navigation, notes, headings, language, metadata, reflow, special
- B — math, accessibility
- Author–blind status disagreements — math, accessibility

### sbc-0087-ar-en

- V — text, order, repetition, visibility, figures, crossrefs, typography, navigation, headings, language, accessibility, metadata, reflow, special
- A — math, tables, lists, notes
- Author–blind status disagreements — crossrefs, navigation

## Tool comparisons

Each row uses one returned artifact from the shared matrix. Policy counts give matched
strict and licensed text occurrences over expected occurrences. Semantic columns give
selectable note text, complete notes, heading labels, and main-order matches over
eligible pairs. Links use the object check for link integrity and target semantics.
Object cells give verified figure coverage and table cell content, then link integrity
and target semantics. Browser cells give clipped text runs and overflowing chapters
at 360 CSS px and 2× font scale. A dash denotes an unavailable or inapplicable result.
The component JSON retains denominators, surplus and excluded candidates, provisional
results, and observations at both widths and font scales.

| Document ID | Tool | Status | Policy strict / licensed | Notes text / complete | Headings / order | Figures / tables / link integrity / target | Browser clipped runs / overflowing chapters |
| --- | --- | --- | --- | --- | --- | --- | --- |
| civic-qld-banana | calibre | scored | 20/44 · 24/44 | — · — | 0/5 · 3/12 | — · — · — · — | 0 · 1 |
| civic-qld-banana | pymupdf | scored | 20/44 · 36/44 | — · — | 0/5 · 0/12 | — · — · — · — | 0 · 1 |
| civic-qld-banana | vermicell | scored | 25/44 · 29/44 | — · — | 0/5 · 0/12 | — · — · — · — | 0 · 1 |
| civic-wmde-cc-guide | calibre | scored | 62/110 · 65/110 | 8/8 · 0/8 | 0/10 · 39/80 | — · — · — · — | 0 · 1 |
| civic-wmde-cc-guide | pymupdf | scored | 19/110 · 57/110 | 8/8 · 0/8 | 0/10 · 78/80 | — · — · — · — | 0 · 1 |
| civic-wmde-cc-guide | vermicell | scored | 75/110 · 78/110 | 0/8 · 0/8 | 5/10 · 47/80 | — · — · 1/1 · — | 0 · 6 |
| hal-licenses-slides-fr | calibre | scored | 14/25 · 21/25 | — · — | 0/6 · 6/9 | — · 1/1 · — · — | 0 · 1 |
| hal-licenses-slides-fr | pymupdf | scored | 13/25 · 17/25 | — · — | 0/6 · 2/9 | — · — · — · — | 0 · 0 |
| hal-licenses-slides-fr | vermicell | scored | 12/25 · 13/25 | — · — | 0/6 · 7/9 | — · 1/1 · — · — | 0 · 0 |
| plos-one-0337884 | calibre | exploratory | — · — | 1/1 · 0/1 | 0/9 · 15/75 | — · — · — · — | 0 · 1 |
| plos-one-0337884 | pymupdf | exploratory | — · — | 1/1 · 0/1 | 0/9 · 17/75 | — · — · — · — | 0 · 1 |
| plos-one-0337884 | vermicell | exploratory | — · — | 1/1 · 0/1 | 8/9 · 31/75 | — · — · — · — | 0 · 5 |
| sbc-0087-ar-en | calibre | scored | 9/26 · 15/26 | — · — | — · 0/1 | 12/12 · — · — · — | 0 · 0 |
| sbc-0087-ar-en | pymupdf | scored | 9/26 · 16/26 | — · — | — · 1/1 | — · — · — · — | 0 · 0 |
| sbc-0087-ar-en | vermicell | refused | — | — | — | — | — |

In the Wikimedia guide, Vermicell had 7 internally consistent typed round trips for
8 reference notes and matched 0/8 exact note bodies. Calibre and PyMuPDF retained 8/8
selectable note texts but had no typed round trips. The separate 1/1 link-integrity
result on Vermicell covers an assessed cross-reference link.

On the common verified text set (Wikimedia, HAL and Queensland), the scores count
whole-passage occurrence matches. Character accuracy has a different denominator.
PLOS contributes provisional results and Vermicell refused the Storybooks Canada PDF.

| Tool | Strict occurrences | Licensed occurrences |
| --- | ---: | ---: |
| calibre | 96/179 | 110/179 |
| pymupdf | 52/179 | 110/179 |
| vermicell | 112/179 | 120/179 |

PLOS provisional math coverage counts passes over assessed formulas. The assessed
subsets differ by tool. The unassessed counts show coverage of the 241-formula inventory.

| Tool | Provisional PLOS math coverage | Unassessed |
| --- | ---: | ---: |
| calibre | 11/33 | 208 |
| pymupdf | 10/10 | 231 |
| vermicell | 40/43 | 198 |

The provisional PLOS visual math review recorded 20 passes, 5 failures and 216
unassessed formulas for Vermicell, and 2 passes, 23 failures and 216 unassessed for
Calibre. PyMuPDF has no visual math judgments. The results describe the assessed
formulas only.

Calibre and Vermicell supply native EPUBs. PyMuPDF extraction feeds the shared writer,
whose markup and omissions affect the structure, object and browser results.
Reference preparation used PyMuPDF text and geometry as evidence. Shared extraction
behavior may favor PyMuPDF on matching and ordering or carry the same omissions into
both sides. Visible-PDF review, publisher evidence and adjudication address specific
disagreements, while parser dependence remains a limit on the comparison.

The browser probe measures Chromium DOM, layout and accessibility-tree observations.
EPUB reader pagination, assistive-technology behavior and full visual fidelity remain
outside that probe. See the [browser method](render-probe.md), [semantic method](semantic-pilot.md),
and [object method](layer-objects.md) for denominators and limitations.

The [editorial controls](editorial-controls.md) distinguish a valid EPUB from a damaged
EPUB that preserves hidden or repeated material and loses visible content. Their editorial
edit counts are 0 and 120 even as the raw-text edit count improves from 127 to 24. The
[browser controls](../tests/test_render_probe.py) contrast flowing, named content with
clipping, broken images, unnamed controls and heading gaps. These synthetic checks
exercise the scoring and observation paths separately from the five-document comparison.

Regenerate both reports from the repository root.

```sh
python -m scripts.layer_pilot
```
