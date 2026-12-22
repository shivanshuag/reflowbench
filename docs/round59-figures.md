# Round 59 · Review suggestions for figures with an extra raster strip

The Round 56 object review found all six panels of a source figure inside an
EPUB raster that also contained a sidebar and page number. The standalone image
comparison had reported `no_plausible_raster`. We used that observation to
design an exploratory diagnostic, then applied the same rule to every Round 56
article figure with that outcome across Calibre, PyMuPDF and Vermicell.
[Round 56 article audit](round56-articles.json) ·
[Round 56 object review](round56-results.md#blinded-model-review)

## Review rule

For each readable standalone spine image, the diagnostic composites
transparency against white and identifies the bounding box of pixels with at
least one color channel 24 levels below white. It considers all four edges by
the same rule. A near-white gutter must run across the entire image content
and measure at least 3% of the content extent along the cut axis. The outer
strip must be at most 15% of that extent and span at least half of the
perpendicular extent. The diagnostic tests the remaining rectangular region
against the full reference crop using the existing guarded PDF appearance
tolerances. Normalized ink difference must be at most 0.06, the largest tile
difference at most 0.35 and the aspect factor at least 0.96. If the rendered
crop falls outside those tolerances, the diagnostic can use the guarded embedded
raster where Round 56 established it.

Multiple qualifying cuts or occurrences, duplicate rasters and competing
references cause the diagnostic to abstain. It also abstains if the standalone
image already had a plausible full-image association. Each suggestion is an
independent review item. The Round 56 verdicts and benchmark scores are
unchanged.

Synthetic controls cover retained content with strips in all four orientations,
a removed panel, a removed legend, an unrelated image, small side marks,
duplicate occurrences, competing references and existing claims.

## Replay status

The Round 56 report has 95 eligible cases across nine articles, with 1 from
Calibre, 65 from PyMuPDF and 29 from Vermicell. Cohort results and follow-up visual
checks are pending. The synthetic controls alone do not establish how often
the method finds a figure in a converted document.

## Scope

The rule requires a nearly white separator, a single cut and a sufficiently
large strip of extra content. It may abstain on attached decorations, small
marks, additional content on several edges or larger unrelated sidebars. It
uses raster similarity and cannot establish captions, placement, reading
order, or image coverage for content spread over several rasters or carried
in unsupported formats. Round 56 motivated the experiment. Independent
validation on a held-out cohort is needed before estimating diagnostic accuracy.

## Reproduce

From the repository root, use the [Round 56 environment](round56.md#rebuild-the-references).
The replay checks the source and artifact digests, rebuilds the Round 56
source crops and checks the original figure decisions before suggesting review.
Set `ROOT` to the directory that contains the Round 56 `sources` and `runs`.

```sh
python -m scripts.figure_margins \
  --sources "$ROOT/sources" --runs "$ROOT/runs" \
  --output "$ROOT/round59-figures.json"
```
