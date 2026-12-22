# Reading quality on five reviewed documents

The same five PDFs produced 14 EPUBs. Vermicell declined the Arabic–English story, so comparisons covering all tools use the other four documents. This calibration reuses the saved conversions. A change in score here reflects the benchmark or its references.

## What should a reader expect?

| Question | Evidence | Important limit |
| --- | --- | --- |
| Did the content survive? | Complete passages, inline notation, table values and image matches | Missing selectable text can be present in a picture. |
| Does the book read in order? | Splits, merges, inversions and permitted moves | A position needs evidence on both sides or a verified document boundary. |
| Can I find and use things? | Heading hierarchy, contents targets, notes, external links, callouts and labels | A working link can lead to the wrong object or an incomplete note. |
| Does it fit my screen? | Pinned Chromium observations at two widths and two font scales | A page can fit even when its equations are illegible. |

The [reading pilot](reading5.md) reports complete passages and screen fit. Its 18 targeted reader checks are useful examples, with a separate [blind challenge](reader-challenge.md) used during development. The [calibration data](calibration5.json) keeps measurements separate. A high conditional percentage on a small matched subset cannot establish a winning converter.

## Inline math in the PLOS article

Each calibrated cell shows **confirmed / failed a check / unassessed**. Confirmation requires the right location, symbols and structure together. A failed check identifies a difference in representation. It does not establish a change in mathematical meaning. The 82 running-text cases include captions. The other 136 formulas sit in table cells. Each slot has its own source and location.

| Converter | Earlier joint passes out of 218 | Running text | Table cells |
| --- | ---: | ---: | ---: |
| Calibre | 5 | 30 / 25 / 27 | 40 / 10 / 86 |
| PyMuPDF | 1 | 29 / 23 / 30 | 56 / 76 / 4 |
| Vermicell | 47 | 80 / 0 / 2 | 121 / 4 / 11 |

Vermicell preserves the structure of 203 formulas. Two share a merged header in Table 5, so **201 of 218** pass all three checks. The four failed checks cover two missing Table 4 labels and the two merged Table 5 labels. See [VM-024 and VM-041](vermicell-findings.md). The remaining 13 comprise two caption and 11 table formulas with uncertain boundaries or locations.

PyMuPDF preserves all 168 table cell values as a sequence of paragraphs under the value normalization rules. The math check still fails 76 of the 136 table formulas. For example, e097 has the right digits, but the exponent in `−7.72881801 × 10⁻⁹` appears on the baseline as `–7.72881801 × 10–9`. Four formulas in split corner cells stay unassessed. The sequence alone earns no credit for accessible headers or native table structure.

Calibre sometimes groups numbers together and separates them from their exponents. A unique caption and closing URL, ordered row labels, a matched column header and complete rows now locate 50 formulas in the first two tables. Ten labels have lost their subscript roles. Another 86 formulas lack reliable cell positions. A matching expression elsewhere in the text cannot prove it belongs to a particular cell. The [notation controls](reflow-controls.md) exercise repeated occurrences and local context across broken lines.

### Checkpoint 1 — Can the scorer recognize a faithful reference?

A generated EPUB uses the reviewed native MathML in every original prose, caption and table slot. The first check missed four formulas because the same sentence appeared twice. The calibrated scorer requires the expected number of matching occurrences and consistent outcomes. For adjacent native equations it uses explicit element boundaries. The final control accepted 218 of 218 intact formulas and rejected 218 of 218 numeric substitutions. All five intact tables passed the relationship checks. The substitutions change captions as well as cells, so the damaged fixture cannot isolate caption accuracy. Separate unit tests swap labels, values and images.

A second set of controls makes smaller changes. In three separate EPUBs the scorer caught all 87 subscript/superscript swaps, all 122 operator changes and both reversed fractions. The 443 unchanged comparisons across those same EPUBs all passed. These counts include repeated tests of the same formula across different mutations. The [data](calibration5.json) lists source formula IDs by verdict under `inline_math.after`, so two runs with matching totals can be checked for different failures.

One [reviewed correction](math-corrections5.json) extends the PDF box and MathML for e011 on page 3. The final parenthesis of `x(t)` is visible and has its own glyph bounds. The original transcription span included it while the MathML ended early. The correction requires the matching PDF, graph, old MathML and source text. The original bundle still reproduces earlier results. This change gives all three outputs credit for that occurrence.

### Checkpoint 2 — Are equivalent layouts treated fairly?

The [placement rules](placement5.md) still require complete moved content. The new checks resolve two additional German imprints by distinguishing list bullets and discretionary breaks from prose and quoted text from an independent anchor. Across 15 checks, three original placements are confirmed, three declarations are misplaced or interrupted, and nine remain unresolved. The nine comprise three Queensland credit groups, three French wordmarks and three incomplete or fragmented publication sidebars. In the Calibre declaration, a line from the Introduction interrupts two unique fragments of the same statement. The French contact line contains the institution name in two EPUBs but cannot establish where the wordmark appears. None of the three Queensland outputs provides a complete selectable second credit. A partial match explains uncertainty without authorizing a move.

Vermicell's two card-style tables retain all 60 values in position, including row labels. Only 36 also retain the expected label relationships. Measuring just the values would hide a real lookup problem. Every PLOS table has a nearby caption in that output, yet none passes all relationship checks.

### Checkpoint 3 — Do the diagnostics agree with the reader evidence?

- **Notes.** The German Vermicell EPUB has seven functional forward and return routes. All eight source notes lose text. Zero notes meet the complete reference requirement. The protocol measures marker location, link function, destination identity and exact body content separately. See [VM-036](vermicell-findings.md).
- **Navigation.** The scorer checks EPUB 3 contents, including navigation hidden from the page, and falls back to the declared EPUB 2 NCX when appropriate. Calibre has 12 entries in the paper, with zero correct heading-label and destination pairs. Across the cohort, correct contents pairs total 0/30 for Calibre, 0/30 for PyMuPDF and 13/30 for Vermicell. External label and URI pairs total 17/23, 0/23 and 12/23 respectively. The story contributes no expected entries to those denominators. External pairing is publication-wide. No network requests check destination availability.
- **Figures.** Calibre preserves the seven paper figures pixel for pixel, with agreeing caption labels. That establishes asset identity. The [reader observations](reading5.md) still matter for usability. An alt string copied from a caption supplies evidence of a markup association alone. The raster check uses a standalone PDF bitmap only when the reviewed region contains that bitmap alone. Other regions use rendered crops. Two disputed poster observations are excluded.
- **Display math.** The raster check finds four weaker review candidates among Vermicell's 23 displays. Similarity is a review lead. It cannot certify a denominator, identify every composite image or prove an equation missing. The [documented failures](vermicell-findings.md) in equations (20)–(22) still require visual evidence.

### Checkpoint 4 — What was hiding in the unassessed cases?

The [first calibration](https://github.com/shivanshuag/reflowbench/blob/ad0f593/docs/calibration5.md) confirmed 19, 19 and 173 equations for Calibre, PyMuPDF and Vermicell respectively. Checking caption text separately from a trailing DOI, identifying comma-delimited formulas and recognizing fixed sequences of table cells resolved another 12, 146 and 17 cases. Every previously determined placement, coverage and structure verdict stayed unchanged. The converters produced the same files throughout.

The linear table check requires a unique caption and closing URL, one paragraph per value in source order and the expected length. A separately transcribed corner can occupy two blocks. The scorer never moves a number to where it would match. Native tables and cards have their own checks. A zero count in the linear probe is meaningful only alongside those other results.

### Checkpoint 5 — Did the additional evidence change earlier decisions?

Against the [previous calibration](https://github.com/shivanshuag/reflowbench/blob/310fdbf/docs/calibration5.md), the new alignment identified 63 more formulas for Calibre and nine each for PyMuPDF and Vermicell. The [blind audit](reader-challenge.md) also found two false alarms in Vermicell’s slash-form derivatives. The strict placement check confirms a previously uncertain interruption. Navigation now rejects duplicate destination IDs even when a duplicate is hidden. This did not alter any verdict on the 14 saved EPUBs.

## Reproduce or check a new conversion

Install the review extra and use the pinned [DocLang bundle](doclang.md), source PDFs and saved EPUBs. The calibration reads the verified bundle directly and regenerates its XML projection to check consistency. No restored review tree is required. The original graph and its reviewed JSON extensions supply relationships and MathML that XML alone cannot express.

```sh
python -m scripts.calibration_pilot --strict-evidence --output work/calibration5.json
cmp docs/calibration5.json work/calibration5.json
python -m scripts.calibration_pilot --strict-evidence --id plos-one-0337884 \
  --epub "$CANDIDATE_EPUB" --output work/candidate.json
python -m scripts.placement_pilot --enhanced --output work/placements-enhanced.json
python -m unittest discover -s tests
```

The candidate command uses the same reviewed source and scoring rules. It excludes the old screen-fit observations because they belong to different EPUB bytes. Run the [render probe](render-probe.md) separately on new outputs. The historical calibration checks the frozen artifact hashes and requires unchanged text counts and split and merge counts. Older replay commands retain their original defaults.
