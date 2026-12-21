# Five-document content comparison

These historical results preserve the automated judgments from the five-document
comparison. The [25-document pilot](pilot25.md#rendered-tables-and-figures) adds
completed rendered table and figure reviews, including these five inputs.

Calibre 9.18.0 returned five EPUBs. Vermicell 1053a24 returned four and refused the Arabic–English storybook under its slide-deck rule. On the 19,546 reference characters matched in both outputs, Calibre recorded 318 edits (1.63%) and Vermicell recorded 152 (0.78%). The PLOS article contributes 81% of the common characters.

## Selectable text

Coverage is aligned reference characters divided by eligible reference characters. Low coverage marks less than half of those characters aligned. Inversions count pairs of shared anchors that appear in the opposite order from the editorial target. Both tools use the same pairs within each document. The refused output has no shared pairs.

| Source | Calibre coverage | Vermicell coverage | Calibre common CER | Vermicell common CER | Calibre common inversions | Vermicell common inversions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Queensland banana factsheet | 28.18% (1,141/4,049) · low | 48.01% (1,944/4,049) · low | 0.00% (0/965) | 0.00% (0/965) | 1/15 | 0/15 |
| Queensland youth justice infographic | 49.73% (1,378/2,771) · low | 91.45% (2,534/2,771) | 1.38% (19/1,378) | 0.00% (0/1,378) | 3/120 | 0/120 |
| French licensing guide | 66.16% (1,664/2,515) | 57.61% (1,449/2,515) | 0.07% (1/1,449) | 0.00% (0/1,449) | 1/78 | 20/78 |
| Arabic–English storybook | 52.11% (506/971) | Refused · 0.00% (0/971) | — | — | — | — |
| PLOS ONE article | 78.62% (15,838/20,144) | 92.04% (18,541/20,144) | 1.89% (298/15,754) | 0.96% (152/15,754) | 20/3,828 | 20/3,828 |
| Four paired PDFs | 67.92% (20,021/29,479) | 83.00% (24,468/29,479) | 1.63% (318/19,546) | 0.78% (152/19,546) | 25/4,041 | 40/4,041 |
| All five PDFs | 67.41% (20,527/30,450) | 1 refusal · 80.35% (24,468/30,450) | 1.63% (318/19,546) | 0.78% (152/19,546) | 25/4,041 | 40/4,041 |

The common-text comparison holds the reference units fixed. Conservative alignment can favor easier text and yield low error rates while leaving many units unresolved. Unresolved text can be split, changed, repeated, rasterized, or missing. These five development inputs and model-reviewed references support an exploratory comparison across axes. They do not establish a converter ranking.

## Separate checks

- **Order.** On shared pairs, Calibre had 25 inversions and Vermicell had 40 out of 4,041. The French licensing guide accounts for most of the difference. On the youth justice infographic, Vermicell had zero inversions among 120 shared pairs and 79 across all 561 of its own anchor pairs. The wider set captures ordering problems outside the common text.
- **Output inventory.** Across the four paired documents, Calibre had 14,936 unassigned output characters and Vermicell had 7,414. The surplus exact-copy signal flagged 10 and 348 characters. Unassigned text can include furniture, semantic content or unresolved matches. Both tools shared 396 of 397 required whitespace tokens on the youth justice infographic.
- **Math.** On 23 PLOS display formulas, reviewed visual fidelity passed 0 for Calibre and 18 for Vermicell. All 18 Vermicell image displays failed selectable-text fidelity. Calibre had 23 unresolved selectable-text judgments. The separate inline review covers two diagnostic instances.
- **Tables and visuals.** Across six table obligations, native tables passed for 0 Calibre outputs and 3 Vermicell outputs. Those three Vermicell tables failed the audited structure and cell-value checks. Automated visual judgments remained unresolved for all 44 figure obligations. The separate French guide raster review identifies 14 Vermicell text units in image pixels without a selectable equivalent.
- **Legacy comparison.** On paired EPUBs, raw character error was 36.45% for Calibre and 37.15% for Vermicell. Ordered editorial error was 34.29% and 34.40%. Across all five inputs, these were 36.09% and 38.94% raw and 34.10% and 36.23% editorial. The legacy all-input metric counts refusal as deletion of the full target.

[Character-error audit](cer-audit.md) · [Raster text review](raster-text.md) · [Vermicell findings](vermicell-findings.md) · [Evidence and routing](content-evidence.md) · [Metrics and reproduction](content-alignment.md) · [Machine-readable results](content-pilot.json) · [Pinned math results](five-math.json)
