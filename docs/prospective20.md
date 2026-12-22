# What happened on 20 new PDFs?

The [follow-up audit](reading-audit.md) revisits these results with additional checks. The original findings below are preserved.

**Vermicell kept the most paragraphs together on the 11 books all tools returned. It also declined nine of the ten bilingual books, and its output failed the most screen-fit checks on the shared set.** The experiment measures specific reading tasks. It cannot establish an overall ranking.

The [20 new PDFs](prospective20-selection.json) comprise ten bilingual Storybooks Canada editions and ten PLOS ONE papers. Their PDF hashes are distinct from each other and from the original 252 candidates. The ten stories were reserved before conversion. The articles were chosen from nearby article numbers using publisher availability and source table and formula counts. The sample is deliberately difficult and comes from just two publishers. For a wider range of publishers see the separate [historical replay](validation20.md).

## Can the reader get an EPUB?

| Converter | Papers returned | Stories returned | Refusals |
| --- | ---: | ---: | ---: |
| Calibre 9.18.0 | 10 | 10 | 0 |
| PyMuPDF 2.3 with the shared EPUB writer | 10 | 10 | 0 |
| Vermicell 1053a24 | 10 | 1 | 9 |

All nine refusals classified illustrated storybooks as slides under W-93. Only the Ukrainian–English story was returned by all three tools. The nine refusals account for 134 prose checks with no Vermicell EPUB. The [full results](prospective20.json) keep those outcomes visible.

## How well do the same 11 books read?

Numbers below are **confirmed / failed / unknown**. Each row uses the same reference material across tools. The numbers measure sampled passages and settings, not the percentage of books that read well.

| Check | Calibre | PyMuPDF | Vermicell |
| --- | ---: | ---: | ---: |
| Complete selectable passages (342) | 136 / 7 / 199 | 140 / 0 / 202 | 315 / 21 / 6 |
| Paragraph flow (342) | 40 / 283 / 19 | 33 / 309 / 0 | 304 / 17 / 21 |
| Inline formula, symbols and structure in place (78) | 4 / 30 / 44 | 6 / 30 / 42 | 34 / 20 / 24 |
| Screen settings without fit problems (44) | 30 / 14 / 0 | 28 / 16 / 0 | 17 / 27 / 0 |

The paragraph probe detected 279 splits in Calibre, 309 in PyMuPDF and six in Vermicell. When the text check cannot establish which fragments make up a complete passage it can abstain even when the flow check detects a split. Zero confirmed text failures with 202 unknowns does not demonstrate perfect text.

The [browser results](prospective20-fit.json) cover all 51 returned EPUBs. Across all returns the pass counts were 65/80 for Calibre, 64/80 for PyMuPDF and 17/44 for Vermicell. Chrome 159.0.8154.107 rendered each book at 360 and 800 CSS pixels, with normal and doubled text. The local startup allowance was extended from 45 to 300 seconds for this run under heavy disk load. Sandbox options and measurement criteria were unchanged. A fit failure can arise from unscaled text, overflow, clipping or a broken image. It does not by itself prove content loss.

## How much ground truth is there?

The [reference lock](prospective20-lock.json) binds exact publisher HTML or XML, PDF bytes and derived obligations. Source processing was isolated from converter results. Conversions ran in parallel with source preparation. The file selection was pinned before conversion, and the reference and scorer were frozen at [98e427f](https://github.com/shivanshuag/reflowbench/commit/98e427f) before scoring. The following evidence is narrower than the [five reviewed references](calibration5.md).

- **Stories.** The publisher pages link to the precise bilingual PDFs. Of 150 retained passages, 138 match normalized PDF text and 12 rely on linked Arabic or Bengali edition pages with the English text confirmed on the same page. Two conflicting passages were excluded. A page offset accounts for a blank page. Either language can come first within a page.
- **Papers.** There are 326 plain article paragraphs confirmed against PDF text. Formula-bearing paragraphs are used separately for 78 publisher MathML checks across four papers. Unique surrounding prose establishes their location in the PDF. It cannot independently confirm every glyph inside the formula.
- **Limits.** These are source-backed samples. There is no comprehensive heading, navigation, image, table or display-equation ground truth for these 20 PDFs. Scores based on a small assessed subset must be read with the unknown count. After inspection these files are development evidence for future changes, so a future prospective run needs fresh sources.

## What did the failure audit find?

A follow-up inspection of the 20 failed Vermicell formula checks found real output errors and benchmark errors. For example, the visible PDF in article 0315508 uses an exponent of −1. Its text layer contains a null character in place of the minus. The EPUB retains the 1 alone. In 0337887 the PDF positions the w below the h, while the EPUB gives both letters the same baseline. See [the converter findings](vermicell-findings.md).

At least two failures in 0337893 are false alarms. A named numerator over a grouped denominator reads correctly as `Deviance/(2N)`, and a conditional entropy expression uses an equivalent vertical bar. Unknowns also include both readable and damaged formulas. A separate [annotation-based check](inline-math.md#experimental-equivalence-check) recognized both valid forms using reviewed source roles. The frozen table above retains the original results.

## Reproduce the experiment

Obtain the exact [listed source files](prospective20-selection.json) as `work/prospective20/pdfs/ID.pdf` and `work/prospective20/sources/ID.html` for books or `ID.xml` for articles. Publisher pages may change, so mismatched hashes stop the replay. Only hashes, locations, code and measurements are published here. Use a fresh output directory for the converter runs.

```sh
python -m scripts.prospective20 --freeze --out work/source-lock.json
cmp docs/prospective20-lock.json work/source-lock.json
python -m scripts.prospective_convert --selection docs/prospective20-selection.json \
  --pdfs work/prospective20/pdfs --sources work/prospective20/sources \
  --output work/prospective20 --calibre "$EBOOK_CONVERT" --vermicell-repo "$VERMICELL"
python -m scripts.prospective20 --reference-lock docs/prospective20-lock.json \
  --out work/prospective20-results.json
pin=$(sha256sum work/prospective20-results.json | cut -d' ' -f1)
export REFLOWBENCH_CHROME_STARTUP_SECONDS=300
for tool in calibre pymupdf vermicell; do
  python -m scripts.prospective_render --results-sha256 "$pin" render --tool "$tool"
done
python -m scripts.prospective_render --results-sha256 "$pin" merge --out work/prospective20-fit.json
```

Fresh runs can differ in packaging bytes and elapsed times. Compare scores using the same sources and tool versions. Replaying the same archived EPUBs and ledgers reproduced the scored JSON byte for byte.
