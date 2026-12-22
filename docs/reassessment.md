# When text survives but the score says it failed

**The two reviewed false alarms now pass.** Across the [25 PDFs](fresh25.md),
the revised check resolved 95 of 620 unknowns. It classified 49 as preserved
and 46 as damaged. The converters and EPUBs stayed the same.

## Round 51 · Recover evidence

![Revised pass, fail and unknown counts on 23 shared documents](reassessment.svg)

The [paired replay](reassessment.json) records totals before and after
and lists each change. All three tools were assessed on 23 shared
PDFs. The two refusals and the scan with empty selectable text remain in the
all-attempts records. Each number below counts passes on the shared PDFs.

| Converter | Prose out of 1,800 | Inline math out of 303 | Paragraph flow out of 1,800 |
| --- | ---: | ---: | ---: |
| Calibre | 1,544 → 1,551 | 90 → 90 | 864 |
| PyMuPDF with the shared writer | 1,574 → 1,628 | 89 → 89 | 316 |
| Vermicell | 1,722 → 1,722 | 204 → 226 | 1,615 |

The largest math change came from one article. All 22 previously failed
Vermicell formulas that now pass are in PMC12669336. A source name such as
Ca can carry a charge as one unit. The new check requires the correct base,
letters, case, order and attached script roles. It still rejects a charge
with only the digit raised. Other controls change the symbols, attachment
and surrounding prose. Evidence for this rule on real papers is concentrated
in a single source.

Twelve PyMuPDF failures became prose passes. A line break can split a word
between paragraphs. When the source text, PDF line end and EPUB boundary
support that reading, the word can count as intact. Paragraph splits still
affect flow. The prose check also handles common ligatures and locally
attested spacing around references and quantities. It can recognize an
extra space inside a word or substantial unrelated text interrupting an
otherwise uniquely anchored passage.

The [original review](fresh25-review.json) guided these changes. Ten of its
17 cases previously agreed with review, two were false alarms and five were
unknown. The revised results agree on all 17. The newly detected damage
includes flattened indices, lost set delimiters, broken compounds and
interleaved columns. This is a regression set.

## Round 52 · Check transfer

We verified the hashes of 124 archived EPUBs across the two cohorts.
Both cohorts have been used in development. The earlier 20-document prose and dense-math baselines reproduced byte
for byte. The revised check retained every original pass. It abstained
where evidence remained insufficient.

| Cohort and check, summed across tools | Comparisons | Unknown before | Unknown after | Former failures now passing |
| --- | ---: | ---: | ---: | ---: |
| 25 PDFs, prose | 5,476 | 531 | 448 | 12 |
| 25 PDFs, inline math | 909 | 89 | 77 | 22 |
| Earlier 20 PDFs, prose | 1,294 | 112 | 110 | 0 |
| Earlier 20 PDFs, inline math | 234 | 49 | 46 | 0 |

One comparison is one eligible passage or formula in one returned EPUB.
The counts include empty-text outputs and exclude unavailable passages in
refused documents. On the earlier set, five unknowns became decisions.
Four failed and one passed. A change in coverage alone cannot prove accuracy.

A separate GPT-6.2 Sol reviewer examined the [six sampled changes](reassessment-review.json)
using rendered PDF pages and EPUB markup. The [sampling protocol](reassessment-protocol.md)
excluded the original 17 examples. The reviewer saw neither score nor tool
label. The formatting itself could reveal the tool. All six judgments agreed
with the revised check. Two preserved passages occupied seven and ten EPUB
paragraphs. Another passage interleaved columns. Math cases included a
preserved charge, flattened subscripts and a preserved Greek letter.
This small sample tests changed decisions. It does not measure the accuracy
of all passes or all failures. No human adjudication was performed.

See also the [table and figure audit](structure-transfer.md).

## Replay

Use the [fresh 25 setup](fresh25.md#reproduce-the-first-run) and the
[earlier 20 setup](prospective20.md#reproduce-the-experiment). The command
requires the exact archived inputs and EPUBs matching the published hashes.
Independent new conversions can differ in file metadata. The public reports
contain evidence summaries, with original PDFs and EPUBs kept separately.

```sh
python -m scripts.reassess --sources "$ROOT/sources" --runs "$ROOT/runs" \
  --previous "$PREVIOUS" --out "$OUT/reassessment.json"
```

The revised checks are opt-in. This preserves the first published measurement
and allows direct comparison. ReflowBench and Vermicell share a maintainer.
