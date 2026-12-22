# How much survived conversion?

**Vermicell kept more paragraphs together and passed more inline formulas on
the 23 PDFs all three tools returned.** It also declined two PDFs. On the
eight math papers, 176 of 183 prose paragraphs passed its flow check, compared
with 27 for Calibre and three for PyMuPDF with the shared EPUB writer.

![Passed, failed and unknown counts for the shared 23 PDFs](fresh25-outcomes.svg)

| Shared checks passed | Calibre 9.18.0 | PyMuPDF 2.3 + writer | Vermicell 1053a24 |
| --- | ---: | ---: | ---: |
| Prose out of 1,800 | 1,544 (85.8%) | 1,574 (87.4%) | 1,722 (95.7%) |
| Flow out of 1,800 | 864 (48.0%) | 316 (17.6%) | 1,615 (89.7%) |
| Inline math out of 303 | 90 (29.7%) | 89 (29.4%) | 204 (67.3%) |

- **Prose** checks for the passage in selectable text, allowing supported
  line-end hyphenation. Text can survive across a paragraph split.
- **Flow** checks paragraph boundaries and relative order. The scorer found
  854 split passages in Calibre, 1,471 in PyMuPDF and 102 in Vermicell.
- **Inline math** requires placement, content coverage and notation structure
  to pass together. The [typography diagnostic](math-typography.md) identified
  two PyMuPDF differences and one Vermicell difference as possible variants.
  It leaves all three strict failures in place.

Unknowns stay in the denominators. For prose, Vermicell had more failures
(54 versus 7 and 12) and fewer unknowns (24 versus 249 and 214).
A low failure count alone can hide many unlocated passages. These are
machine judgments. The checks cannot establish complete semantic equivalence.

## All 25 attempts per tool

| Tool | EPUBs with text | Empty text | Refused | Prose passed | Flow passed | Inline math passed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Calibre | 24 | 1 | 0 | 1,560 | 880 | 90 |
| PyMuPDF + writer | 25 | 0 | 0 | 1,590 | 316 | 89 |
| Vermicell | 23 | 0 | 2 | 1,722 | 1,615 | 204 |

There were no converter errors or timeouts. The scan had no selectable output
in Calibre. Both Calibre and PyMuPDF had six unknown passages on it.
Vermicell declined the scan (W-91) and the Bengali–English story (W-121).
Those 38 passages are unavailable for Vermicell. All 303 formulas remained
comparable. Calibre logged a missing OpenGL library while generating default
covers. Cover quality is outside these checks.

## What we checked

The [selection](fresh25-selection.json) covers 990 PDF pages, eight languages and
18 publisher or imprint names. Some imprints share an owner. The exact PDF editions
are new to these tests. Some stories have appeared in other language editions.
ReflowBench and Vermicell share a maintainer.

| Source | PDFs | Prose passages | Inline formulas |
| --- | ---: | ---: | ---: |
| Research papers selected for math | 8 | 183 | 245 |
| Papers selected for their tables | 7 | 207 | 58 |
| Open books | 4 | 1,313 | 0 |
| Bilingual picture books | 5 | 129 | 0 |
| Archival scan with a linked transcript | 1 | 6 | 0 |
| Total | 25 | 1,838 | 303 |

The unit is a passage or formula. A long book can dominate prose counts.
Four books supply 71% of the prose. None of these results estimates the
fraction of all pages or characters preserved.

We paired publisher HTML with book paragraphs and bilingual story pages,
article XML with PDF prose and math context, and a National Archives scan
with the preamble and first five complete sections of its linked transcript.
The formula check uses publisher MathML where the surrounding text could
be located. Only 303 of 1,812 inline formula elements in article bodies met
the extraction and context requirements. The selection favors material
with recognizable text. Ambiguous text layers and image-only math need
further review. The [reference inventory](fresh25-lock.json) records
table and figure counts where available. These counts give no credit for
table structure, image quality, footnote linking or navigation.

## Independent checks

Three GPT-6.2 Sol reviewers split the [17 sampled cases](fresh25-audit.json).
Each checked the rendered PDF page and corresponding EPUB passage or markup.
The assignment covered one case per populated tool, check and verdict combination.
Vermicell had no unknown inline formulas. The [case report](fresh25-review.json)
includes page numbers, reasons and paragraph splits. No scores were changed.

| Machine verdict | Preserved on review | Damaged on review | Unclear |
| --- | ---: | ---: | ---: |
| Passed | 6 | 0 | 0 |
| Failed | 2 | 4 | 0 |
| Unknown | 1 | 4 | 0 |

Two of six reviewed failures were false alarms. Vermicell kept both charge
characters raised in Ca²⁺ on page 6 of PMC12669336. PyMuPDF preserved the
wording on page 40 across paragraph breaks, including a wrapped word.
None of six reviewed passes contained observed damage. Among cases with a
machine decision, false positives occurred in 2 of 8 preserved examples and
false negatives in 0 of 4 damaged examples. These small, deliberately balanced
counts cannot establish a corpus-wide error rate.

Unknowns deserve a separate review queue. Calibre interleaved columns and
displaced set braces, PyMuPDF flattened a subscript, and Vermicell inserted
a space within a compound. The fifth example retained the text with many
paragraph splits. See the [spacing findings](vermicell-findings.md#fresh-25-document-comparison).

Machine verdicts were hidden from reviewers. The aliases concealed converter
names, though output style can reveal them. During a final stylesheet check,
one reviewer saw generator metadata for one math example after forming a
preliminary judgment. A fourth reviewer independently confirmed both math
judgments from that assignment. The reviewers used the same model family.
These are spot checks with limited independence, with no human adjudication.

## Reproduce the first run

The [review protocol](fresh25-protocol.md) preceded conversion. Commit
`529e5c4` froze the input and scoring hashes, converter versions and
sampling rule. Use the [pinned setup](prospective20.md#reproduce-the-experiment)
and run from the repository root. Set `ROOT` to a fresh absolute directory,
`CALIBRE` to ebook-convert and `VERMICELL` to the clean converter checkout.
The source fetch verifies upstream bytes. Changes upstream can prevent a replay.

```sh
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
python -m scripts.fresh25_sources --root "$ROOT/sources" --fetch
python -m scripts.fresh25 --root "$ROOT/sources" freeze --out "$ROOT/lock.json"
cmp docs/fresh25-lock.json "$ROOT/lock.json"
pin=88432f42f7783696f98184ce5f2a9349792dacb8efabe39b18fa446a6e7ce9b5
python -m scripts.fresh25 --root "$ROOT/sources" convert \
  --runs "$ROOT/runs" --lock "$ROOT/lock.json" --lock-sha256 "$pin" \
  --calibre "$CALIBRE" --vermicell-repo "$VERMICELL"
python -m scripts.fresh25 --root "$ROOT/sources" score \
  --runs "$ROOT/runs" --lock "$ROOT/lock.json" --lock-sha256 "$pin" \
  --out "$ROOT/scores.json" --audit-out "$ROOT/audit.json" \
  --review-dir "$ROOT/blind" --review-key "$ROOT/key.json"
```

Run times, generated EPUB metadata and random review aliases can vary.
Keep the key, ledgers, EPUBs, page images and extracted material local.
The [first report](fresh25.json) includes the artifact hashes, coverage,
literal prose check, flow, math components and notation diagnostics.


After recording the independent labels, join them and draw the chart with
the following commands. Supply one JSON object per reviewer, keyed by the
assigned alias. Each entry contains `status` (preserved, damaged or unclear),
`page` (one-based or null), `paragraph_split` (boolean or null) and a short
public `reason`.

```sh
python -m scripts.fresh_review --index "$ROOT/blind/index.json" --key "$ROOT/key.json" \
  --labels "$ROOT"/labels/*.json --out "$ROOT/review.json"
python -m scripts.fresh_chart --report "$ROOT/scores.json" --out "$ROOT/chart.svg"
```
