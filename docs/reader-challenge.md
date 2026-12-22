# Blind spot checks on the mathematics paper

The [follow-up audit](reading-audit.md) revisits these results with additional checks. The original findings below are preserved.

The task was to find discrepancies between automated measurements and what a reader could see. The sample was chosen to investigate difficult cases. It cannot estimate accuracy across the corpus.

A fresh model reviewer compared PDF pages 2, 6 and 8 with numbered EPUB screenshots without access to converter names, code or scores. A second reviewer independently checked the derivative and the large display in the second output. The numbered outputs were PyMuPDF, Vermicell and Calibre in that order. Most screenshots used Chromium at 800 CSS pixels and normal text size. The Calibre display used MuPDF because the Chromium text locator could not isolate its label. An item outside the frame remained unknown. These reviews are development evidence. Routine scoring requires no model calls.

| Task | PyMuPDF | Vermicell | Calibre |
| --- | --- | --- | --- |
| Read the three coefficient subscripts on p. 2 | Baseline digits | All three lowered | Small baseline digits |
| Read the derivative in the same sentence | Fraction split across lines | Standard slash notation | Numerator and denominator displaced |
| Read the first coefficient label in Table 1 | Outside frame | Subscript preserved | Flat digits |
| Read the negative exponent in the sixth coefficient row | Baseline exponent | Raised exponent | Exponents displaced |
| Find the second coefficient at time 0.1 | Number present, time header outside frame | Correct value with time association | Number present, time header outside frame |
| Read equation (22) | Visible final row damaged, earlier rows outside frame | Clipped formula and detached intervals | Powers and braces displaced |

## What changed after review

Both reviewers accepted the slash-form derivative. The previous grouping rule rejected it. The calibrated check now accepts matching orders on the differential and variable when the source is a bare differential quotient. Arbitrary compound denominators still require grouping. This addresses a false alarm in [VM-040](vermicell-findings.md).

Both reviewers also identified the clipped Vermicell display. A working text alternative or similar-looking raster cannot establish that the display is complete. The [pixel diagnostic](visual-challenge5.json) reports it as unassessed. The visual finding remains recorded under [VM-008](vermicell-findings.md). Leaving the automated verdict open avoids treating one screenshot as an automatic rule for all images.

## What the raster test can prove

The diagnostic compares standalone image pixels or reviewed PDF crops against images reached through the EPUB spine. It checks associated labels separately. Controlled examples detect swapped labels, a cropped figure and a missing region in an equation. They accept transparent margins and exact integer enlargement. Duplicate images and unrelated alternatives can remain unresolved.

In 87 reviewed figure comparisons across the 14 EPUBs, 14 had exact pixel matches, two were ambiguous and 71 had insufficient evidence. Seven of the exact matches also had agreeing labels. No display among 69 comparisons had sufficient pixel evidence. Testing 3× PDF crops alongside 2× crops did not yield an exact match for the 23 Vermicell displays. Native notation, composite images, resampling and loss of resolution all limit this test.

```sh
python -m scripts.visual_challenge --out work/visual-challenge5-repeat.json
cmp docs/visual-challenge5.json work/visual-challenge5-repeat.json
```
