# Tables and figures in the 25-document comparison

**A table can lose its structure even when every word survives.** In a
Spanish textbook, the last row of a conjugation table became a paragraph
immediately below the table in Vermicell. In a research paper, second-level
column headings stayed bold but lost their header roles. The
[converter findings](vermicell-findings.md#multi-level-table-headers)
identify the pages and markup.

## How much could we check?

The [article report](fresh25-structure.json) uses publisher JATS and PDF
pages. The [book report](fresh25-books.json) uses the four HTML editions
and their PDFs. The same evidence was checked against all three tools.
These are development results on archived outputs. ReflowBench and Vermicell
share a maintainer.

| Source | Tables with PDF evidence | Isolated raster candidates |
| --- | ---: | ---: |
| 15 article bodies | 53 of 71 | 49 of 98 |
| Four books | 55 of 81 | 3 of 3 HTML figure tags |
| Total | 108 of 152 | 52 of 101 |

The inventory excludes three tables and 15 figures outside article bodies.
HTML figure tags omit other illustrations, and HTML tables can include
layout examples. The bilingual stories and archival scan have no comparable
structure references in this audit. The counts describe selected objects,
not every picture or table in 990 pages.

## Round 51 · Compare articles

The [first pass](fresh25-structure-initial.json) accepted 57 tables using row
evidence anywhere on the caption page. Table 10 and Table 11 of PMC12704617
share a page. To prevent one table supplying evidence for another, we limited
row matching to the region under the caption and before the next table.
Four references lost support. The revised comparison keeps them uncovered.

Of the remaining 53 tables, Vermicell had ten native structure matches,
one confirmed mismatch, 39 unresolved mappings and three cases without a
native table in the EPUB. Calibre and PyMuPDF with the shared writer
had no native tables for any of these checks. A text-only representation
or an image can still contain information.

## Round 52 · Compare books

Vermicell emitted 26 native tables across the books. Nineteen mapped uniquely
to supported references. All 19 differed in structure. Three retained the
full cell text. The remaining 36 supported references had unresolved mappings.
A missing row can shift every later row. Only securely aligned equal-width
rows contribute individual cell differences. An earlier positional comparison
suggested 20 numeric differences. The alignment check retained one.
The page review below explains why even that last flag was misleading.

| Tool | Book tables with at least one selectable row out of 55 | Native tables emitted across the books |
| --- | ---: | ---: |
| Calibre | 51 | 0 |
| PyMuPDF with shared writer | 55 | 0 |
| Vermicell | 35 | 26 |

A matching row can occur in prose. One row does not demonstrate that the
remaining data, header roles or column spans survived.

## What happened to the figures?

| Tool | Exact decoded pixels | Similar, requires review | Ambiguous | No plausible standalone raster |
| --- | ---: | ---: | ---: | ---: |
| Calibre | 14 | 35 | 1 | 2 |
| PyMuPDF with shared writer | 0 | 0 | 0 | 52 |
| Vermicell | 1 | 38 | 0 | 13 |

Rendering can change pixels even for a direct copy. We first located an
isolated PDF image near the corresponding caption, then compared the rendered
crop to images in the EPUB spine. For a subset we also checked the embedded
PDF image directly. This path guards against masks, transformations,
overlapping paint, ambiguous occurrences and disagreement with the visible
PDF. A unique exact decoded copy establishes the presence of the artwork.
It cannot establish caption linkage, placement, screen fit or accessibility.

The [spot checks](fresh25-structure-review.json) include two confirmed
copies and two recognizable diagrams with remaining visual differences.
Similarity alone cannot rule out a changed label. No plausible raster
means the check could not identify a standalone image. Vector graphics,
composites or full-page pictures can evade it.

## Round 53 · Resolve ambiguous table identities

The [ordered-row comparison](fresh25-table-alignment.json) paired four of the
39 unresolved article tables with a native Vermicell table. These are
additional comparisons, **not four new passes**. The check needs a strict
majority of rows in order, at least two informative exact rows unique on
both sides, matching spans, no competing table and matching numeric
profiles between anchors. Existing mappings have priority. The report
lists differences within the supported rows and intervals needing review.

Of the 35 still unresolved, 27 had too few matching rows, three had competing
tables, three differed in numeric profiles and two lacked enough unique
ordered rows. The other tools had no native article tables to pair.
The main remaining limitation is the need to distinguish a partial table
from an unrelated table with similar headings. Preserving uncertainty is
important when a wrong pairing could hide a changed number.

## Round 54 · Check the questionable cells

We inspected the rendered PDFs, source HTML and archived EPUB markup for
all five aligned book cells with different text. In all five, the words
survived across neighboring rows. The [row associations were damaged](vermicell-findings.md#wrapped-cell-content-becomes-a-separate-row).

The [first aligned report](fresh25-books-initial.json) also flagged different
numbers in one cell. Its HTML ordered list had implicit ordinals. The EPUB
spelled the numbers out and split the list between two rows. The reviewer
confirmed that all five numbers were present on the page and in the EPUB.
The revised diagnostic leaves numeric comparisons involving list markup
unassessed and retains the text and structure differences. This avoids
mistaking generated list markers for changed data. The trade-off is that
numbers inside lists need separate review. In the final run, 397 aligned
Vermicell cells had comparable numeric token sequences, including cells
without numbers. None differed under the literal ASCII-digit check. One
list cell remained unassessed. Another 117 source cells could not be
compared even within the 19 mapped tables. The 36 remaining eligible
book tables lacked a confident mapping. The zero applies only to the
aligned, comparable subset.

## Reproduce

Use the [frozen setup](fresh25.md#reproduce-the-first-run) and the archived
artifacts matching the recorded hashes. Supply a fresh output directory.

```sh
python -m scripts.fresh_structure --sources "$ROOT/sources" --runs "$ROOT/runs" \
  --output "$OUT/articles.json"
python -m scripts.book_structure --sources "$ROOT/sources" --runs "$ROOT/runs" \
  --output "$OUT/books.json"
python -m scripts.table_alignment --sources "$ROOT/sources" --runs "$ROOT/runs" \
  --baseline "$OUT/articles.json" --output "$OUT/alignment.json"
```
