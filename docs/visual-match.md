# Raster image diagnostics

Install the `review` extra to use the Pillow-based comparison. The command
associates each EPUB filename stem with the same candidate ID in the source
manifest. It reports evidence for figures and display equations, including
unlabeled proposals.

```sh
reflowbench visual-match work/source/manifest.json \
  work/epubs/sample-id.epub \
  --output-dir work/matches
```

The default scope is unreviewed source proposals. Add `--frozen decisions.json`
with the output of the [source review freeze](visual-freeze.md) to compare only
accepted crops in that preview. The per-EPUB JSON records the scope and hashes
of the inputs. Frozen reports retain the reviewer kind. An EPUB whose candidate
has no crops in the selected scope is reported as `uncovered`. Source crop
hashes are verified against the manifest.

Matching considers local raster `img` occurrences in logical EPUB spine
order. Multiple occurrences of the same member are distinct. Exact matching
compares decoded RGBA pixels and dimensions. Approximate comparison composites
against white, trims near-white margins, normalizes to a fixed grid and
penalizes mismatched aspect ratio, image differences relative to ink and
localized tile differences. A coarse thumbnail filter rejects dissimilar
pairs before computing the detailed comparison.

A unique exact pair receives `exact_pixels`. Near ties, repeated occurrences
and competing reference claims produce `ambiguous`. A mutually unique
approximate candidate receives `review` with a hint about rendering
differences, clipping or local content changes. These hints are heuristics.
When a matching raster is absent or falls below the similarity threshold, the
reference receives `no_plausible_raster`. That status can also occur when an
equation was converted to MathML or an image was substantially redrawn.
Per-reference reports retain up to five ranked candidates.

The synthetic controls change a plus glyph to a minus, clip a formula,
rescale it with wider margins, repeat identical images, and omit the image.
The rescaled image and glyph substitution both require review. The local
difference hint distinguishes them in these controls. Repeated occurrences
are ambiguous. The clipped and omitted controls produce no plausible match.
The thresholds are heuristic settings calibrated on those controls. They do
not measure semantic fidelity or cover all shape changes. Even exact pixels
say nothing about CSS layout, reading order, caption association, or source
crop completeness. The matcher leaves CSS backgrounds, SVG, MathML, animated
rasters, external URLs and adaptive image alternatives outside its scope.
