# When several formulas share one sentence

[Page 7 of article 0337893](https://doi.org/10.1371/journal.pone.0337893) shows why dense paragraphs are difficult. A covariance matrix, two different subscripts and a product all appear within a few words. In the simulation paragraph alone, the [earlier check](reading-audit.md) left 53 of 63 formula comparisons unresolved.

## What the PDF and the EPUBs show

The examples below compare the visible page with the stored markup. They describe two locations in paragraph 31. Each source ID refers to the publisher XML. The first expression has a subscript S on R. The second has an exponent k on a bracketed fraction.

| Output | Matrix product and following R (e036–037) | Bracketed fraction (e053) |
| --- | --- | --- |
| Calibre | The multiplication dots move outside the product into the surrounding sentence. | The bracket and k appear before the words “This determines”, well before the expected location. |
| PyMuPDF | Letters remain selectable but the S after R has no subscript markup. | Opening bracket, numerator, denominator and closing bracket occupy separate paragraphs. |
| Vermicell | The subscript on Σ survives. Both occurrences of R with subscript S become baseline RS. | The denominator precedes the numerator in the stored text. The bracket loses its exponent and a subscript k appears after the prose word “of” on the previous line. |

The page shows the raised k just below the line containing “standard deviation of”. The publisher source also places k on the bracket. These observations establish a placement error. They do not establish the converter’s internal cause. See [VM-045, VM-049 and VM-050](vermicell-findings.md).

## Measuring the change

For 78 source formulas across four papers, each assessed in three EPUBs, the check resolved **44 of 93 previously unknown outcomes**. Of those, 22 passed and 22 failed. All 141 previously assessed outcomes kept their verdict. The comparison uses the same archived EPUBs, so the changes measure what the benchmark can establish.

| Tool | Pass before → after | Fail before → after | Unknown before → after |
| --- | ---: | ---: | ---: |
| Calibre | 6 → 8 | 36 → 40 | 36 → 30 |
| PyMuPDF | 8 → 16 | 37 → 52 | 33 → 10 |
| Vermicell | 34 → 46 | 20 → 23 | 24 → 9 |

The simulation paragraph accounts for 28 newly assessed cases. Two slots near its end still share an ambiguous boundary in PyMuPDF and Vermicell. The benchmark can confirm the positions of other formulas in the same sentence without guessing where to split that pair.

Vermicell’s three new failures include the two R subscripts above and an extra vertical bar before H(CEP). The earlier two valid alternatives remain in the failure column for this comparison. Applying the [separate notation review](reading-audit.md#when-different-notation-is-valid) as well would give 48 passes, 21 failures and nine unknowns. Other differences may still need review. Neither result estimates accuracy on unseen PDFs.

## Cross-check on a second article

The [calibration replay](dense-calibration5.json) uses the previously reviewed [article 0337884](calibration5.md), with 218 formulas per tool including 136 table slots. The original per-formula scores reproduced. Applying the earlier window check first resolved ten additional outcomes across the three tools. The dense check then resolved another 14. It leaves table and caption measurements alone.

| Tool | Unknown after window check | New passes | New failures | Still unknown |
| --- | ---: | ---: | ---: | ---: |
| Calibre | 112 | 3 | 3 | 106 |
| PyMuPDF | 25 | 7 | 1 | 17 |
| Vermicell | 13 | 0 | 0 | 13 |

For example, the PyMuPDF text preserves the variable t in e012 but loses the fraction and script structure of the derivative in e013. The two receive separate verdicts. Vermicell’s remaining unknowns are in captions and table cells. This is a compatibility check on a known article from the same publisher.

## How the check decides

1. Find the same prose on both sides of a group in the reference and EPUB. Require a unique location. The formula being tested gets no vote in choosing among duplicate occurrences.
2. Find the intervening text in order. For example, “, where” can separate the matrix product from the following symbol. A line break can occur within that phrase. A repeated separator can create several possible divisions.
3. Score an individual formula only if the possible divisions agree on its boundaries. Native MathML provides an explicit boundary. A space alone between two textual expressions does not. Other formulas in the same group can still be assessed.
4. Compare the contents of each located region with the publisher MathML. Check characters and script attachment separately. An empty region between reliable boundaries fails. A region that might contain an opaque image requires more evidence.

The style check lets explicit bold and italic markup represent mathematical letter variants. In e039, the combination of bold and italic D, bold 1 and a lowered bold italic k x k matches the source. In e037, bold italic RS still lacks the lowered S. This check reads markup and cannot verify arbitrary CSS or fonts.

The tests cover swapped formulas, missing and duplicated operators, displaced symbols, script changes, duplicate passages and valid alternative spellings. The location check is independent of paragraph flow. A split formula can pass a notation check while its paragraph still fails the reading check.

## Replay

Use the archived [prospective inputs](prospective20.md#reproduce-the-experiment), [calibration files](calibration5.md) and a fresh output path.

```sh
out=$(mktemp -d)
python -m scripts.dense_math --out "$out/dense-math20.json"
cmp "$out/dense-math20.json" docs/dense-math20.json
python -m scripts.dense_calibration --out "$out/dense-calibration5.json"
cmp "$out/dense-calibration5.json" docs/dense-calibration5.json
```

The [slot report](dense-math20.json) records placement, character coverage, structure and the combined verdict. The [two reviewed notation alternatives](reading-audit.md#when-different-notation-is-valid) are a separate experiment. This replay uses the original window scores as its baseline so that every change can be attributed to the new location check.
