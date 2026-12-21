# 25-document reflow pilot

Independent model reviewers checked the reference layers for 25 PDFs covering
121 pages, 12 languages and 19 publishers. The set includes civic publications,
bilingual storybooks, research articles and other long-form documents. The pilot
uses model-reviewed references and rendered-output judgments. Human gold
annotations and official leaderboard scoring are outside its scope.

Calibre 9.18.0 returned 25 EPUBs, including a Finnish leaflet with zero
selectable text. Vermicell 1053a24 returned 18 and refused six bilingual
storybooks and the Finnish leaflet. The five original inputs reuse their frozen
conversion outcomes. The other 20 were converted for this pilot. The diagnostic
`orleans-share-protect` was excluded because catalog metadata conflicted with
the cover.

## Selectable text and reading order

| Input set | Measure | Calibre | Vermicell |
| --- | --- | ---: | ---: |
| All 25 | Aligned character coverage | 60.81% (111,156/182,802) | 83.61% (152,841/182,802) |
| Paired 18 | Aligned character coverage | 62.38% (105,810/169,624) | 90.11% (152,841/169,624) |
| All 25 | Inversions on each tool's anchors | 124/12,595 | 363/18,131 |
| Paired 18 | Inversions on each tool's anchors | 124/11,292 | 363/18,131 |
| Both sets | Inversions on shared anchors | 106/10,266 | 152/10,266 |
| Both sets | Character error on shared text | 0.68% (686/100,180) | 0.49% (487/100,180) |
| All 25 | Ordered editorial character error | 34.21% (66,127/193,321) | 19.30% (37,312/193,321) |
| Paired 18 | Ordered editorial character error | 32.98% (59,350/179,932) | 13.30% (23,923/179,932) |

Aligned coverage uses the full eligible text denominator, including refusals.
Shared-anchor comparisons use the same within-document pairs and only the
492 units aligned in both outputs. This intersection is identical in both
sets because a refused conversion contributes no shared units. Alignment can
leave split, heavily changed, repeated, rasterized or missing passages
unresolved. Vermicell aligned 32.8% of eligible characters in the Japanese
conversation-corpus paper, but all 89 unresolved units occur in the output
after removing whitespace, a check for presence only. [Vermicell findings](vermicell-findings.md)

The ordered editorial score uses a separate target, treats
linearized math as literal text and charges refusals as full reference deletion.

## Rendered tables and figures

Model reviewers compared source PDF crops and offline EPUB renders with the
packaged styles, then checked markup for structure and accessible equivalents.
The review used fixed desktop viewports. Each cell gives counts in the order
**pass / fail / unassessed**. All 59 unassessed Vermicell figure obligations
come from refusals. Both input sets contain the same 14 tables. Neither
converter passed any table accessibility obligation.

| Object dimension | All Calibre | All Vermicell | Paired Calibre | Paired Vermicell |
| --- | ---: | ---: | ---: | ---: |
| Table coverage | 13 / 1 / 0 | 13 / 1 / 0 | 13 / 1 / 0 | 13 / 1 / 0 |
| Table visual legibility | 0 / 14 / 0 | 11 / 3 / 0 | 0 / 14 / 0 | 11 / 3 / 0 |
| Table cell content | 4 / 10 / 0 | 10 / 4 / 0 | 4 / 10 / 0 | 10 / 4 / 0 |
| Table relationships | 1 / 13 / 0 | 4 / 10 / 0 | 1 / 13 / 0 | 4 / 10 / 0 |
| Table native markup | 0 / 14 / 0 | 6 / 8 / 0 | 0 / 14 / 0 | 6 / 8 / 0 |
| Table accessibility | 0 / 14 / 0 | 0 / 14 / 0 | 0 / 14 / 0 | 0 / 14 / 0 |
| Figure coverage | 93 / 19 / 0 | 38 / 15 / 59 | 36 / 17 / 0 | 38 / 15 / 0 |
| Figure visual fidelity | 90 / 22 / 0 | 36 / 17 / 59 | 34 / 19 / 0 | 36 / 17 / 0 |
| Figure association | 71 / 41 / 0 | 31 / 22 / 59 | 18 / 35 / 0 | 31 / 22 / 0 |
| Figure accessible equivalent | 5 / 107 / 0 | 6 / 47 / 59 | 3 / 50 / 0 | 6 / 47 / 0 |

There are 112 figures in the full set and 53 in the paired set. The five added
bilingual storybooks account for 42 Calibre scene illustrations with preserved
association and empty image alternatives. Across the paired set, Vermicell
passed 11 of 14 table legibility checks and four relationship checks. Calibre
passed zero and one respectively. Both converters missed plot traces in some
articles, even where axis labels and captions survived. Other visual
obligations are included in the machine-readable results.

The text report also carries the pinned PLOS display-math review. Vermicell
passed visual fidelity for 18 of 23 displays, all 18 as images that failed
selectable-text fidelity. Calibre passed zero visual checks and left all 23
selectable-text checks unresolved. These math judgments cover a single article.

## Data and reproduction

Public results contain aggregate and per-document counts and hashes. Proof
crops, reference text, rendered EPUBs and conversion artifacts stay local.
The pilot reflects the mix of inputs, converters, versions and review
conditions listed here. A single viewport and model inspection of markup give
limited evidence about reader and assistive-technology behavior.

- [Ordered editorial and raw text results](verified25.json)
- [Content alignment and shared-anchor results](content25.json)
- [Rendered object results](objects25.json)

Use the document IDs and source pins in the reports to identify PDFs in the
catalog. Use the runner to produce EPUB and refusal records, or supply the
original pinned artifacts to replay the published scores. Prepare local source
packs with the annotation workflow, then freeze them and compare using
`python -m scripts.reviewed_comparison`. Run
`python -m scripts.content_run` with the frozen manifest, ordered editorial
report and pinned math reviews. The content runner accepts the editorial and
math summaries via `--pilot` and `--math-pin`. Exact replay requires local
inputs that match the published pins. [Catalog](catalog.md) ·
[Runner](runner.md) · [Annotations](annotations.md) ·
[Freeze and compare commands](reviewed-comparison.md) ·
[Content runner command](content-alignment.md#reproduce)

For the rendered review, save one assessment per obligation under the pilot
root. Generate a local ID list from the public results and run the object
pilot against those packs and conversion records. [Review format and pilot file
layout](object-fidelity.md)

```sh
jq -r '.documents[].id' docs/verified25.json > "$PILOT_ROOT/ids"
python -m scripts.object_pilot --root "$PILOT_ROOT" \
  --pdfs "$PDFS" --ids "$PILOT_ROOT/ids" > "$REPORT"
```
