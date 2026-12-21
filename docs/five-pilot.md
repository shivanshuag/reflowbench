# Five-document editorial pilot

On 21 December 2026, Calibre 9.18.0 returned EPUBs for all five PDFs and
vermicell-epub 1053a24 returned four. Vermicell declined the Arabic–English
storybook under its slide-deck rule. Among the four paired outputs, editorial
edit totals were close. Vermicell had fewer editorial edits on the Queensland
banana factsheet and the PLOS article. Calibre had fewer on the Queensland
intensive case management infographic and the one-page French licensing guide.

An independent model reviewed all 25 source pages. All five bundles met the
verified-transcription criteria for source identity, normalized transcription,
retention, and reading order, with zero outstanding disputes. The model review
withheld exact PDF math visual equivalence for PLOS. These are exploratory
measurements of agreement with model-reviewed references. The pilot carries no
official ranking or human approval. The converter outputs existed before the
freeze. Separate source reviewers worked without consulting those outputs, and
the comparison ran after the source hashes were frozen. This is an open
development pilot. The inputs were available during development.

The two `civic-qld` IDs refer to Queensland government publications.
`civic-qld-banana` is *Improving profitability with Banana Best Management
Practices*, and `civic-qld-intensive` is the *Intensive case management
infographic* on youth justice. The one-page French licensing guide uses a diagram corroborated by the publisher’s
original, and the PLOS article has publisher JATS evidence.
[French diagram](https://fabriquerel.org/wp-content/uploads/CC-BY_fabriqueREL2.pdf)
· [PLOS article](https://doi.org/10.1371/journal.pone.0337884)

| Bin | Documents | Calibre raw | Vermicell raw | Calibre editorial | Vermicell editorial |
|---|---:|---:|---:|---:|---:|
| Paired EPUBs | 4 | 36.45% | 37.15% | 34.29% | 34.40% |
| All inputs | 5 | 36.09% | 38.94% | 34.10% | 36.23% |

The verified-transcription bins have identical membership and totals. Each cell
shows character edits as a percentage of reference characters. Lower percentages
indicate closer agreement with the corresponding reference. Raw counts use the full
transcription. Editorial counts use the plan's ordered target, which can remove
furniture, relocate text, or leave visual material out of the text score. The all
bin counts refusal as deletion of the full applicable target. Every alignment in
this run finished without using an upper bound.

| Source | Calibre raw | Vermicell raw | Calibre editorial | Vermicell editorial |
|---|---:|---:|---:|---:|
| Queensland banana factsheet | 52.97% | 52.64% | 66.05% | 60.15% |
| Queensland intensive case management infographic | 48.51% | 50.14% | 47.26% | 49.04% |
| French licensing guide | 50.32% | 69.04% | 34.95% | 59.46% |
| Arabic–English storybook | 24.09% | 100.00% (refused) | 27.51% | 100.00% (refused) |
| PLOS ONE article | 30.35% | 28.87% | 27.68% | 26.14% |

PLOS formulas contribute to character counts as linearized notation. The
separate math diagnostic distinguishes coverage, visual fidelity, meaning,
structure, and selectable text. In one article, the visual check passed for
0 of 23 displays in Calibre and 18 of 23 in Vermicell under the recorded Chromium
conditions. The focused inline review covers two instances, while the wider
inline inventory retains unresolved outcomes. The image-based displays that
passed the visual check can still fail the selectable-text check.
[Diagnostic method](math-quality.md) · [Math counts](five-math.json)

The machine-readable report preserves input and output hashes, review scope
statuses, exception counts, and bounds. [Pilot counts and hashes](five-pilot.json)
· [Freeze and comparison workflow](reviewed-comparison.md)
· [Vermicell findings](vermicell-findings.md)
