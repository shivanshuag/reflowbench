# Source visual reference proposals

Run from the repository root with the review dependencies installed.

```sh
python scripts/visual_sources.py
```

The builder checks all eight JATS and PDF pairs against the SHA-256 pins in
[the source draft pilot](source-draft-pilot.json) before writing crops. The
default inputs are `work/xml` and
`work/pdfs`. The default output is
`work/source/manifest.json`, with PNGs in its sibling
`crops` directory. Use `--output` with a fresh directory to reproduce an
existing run. The builder refuses to overwrite a manifest.

Each proposal identifies the article, JATS element ID and label, one-based
PDF page, crop and label bounding boxes in PDF points measured from the top
left, and the PNG path, SHA-256 and dimensions. PyMuPDF renders the
recorded crop at 144 DPI in opaque RGB with annotations disabled. The manifest
records the renderer version, source pins, and the SHA-256 of the pilot pin
file. Reproduce byte-level results with the recorded renderer version.

## Eligibility and review

- Numbered body display equations need a stable JATS ID and MathML. The
  builder excludes multirow MathML tables and ambiguous PDF geometry. It
  looks for the isolated equation number at the PDF right margin, including
  a known PDF text encoding for parentheses, and uses the nearby text
  geometry to place a crop around the formula. The crop omits the number.
- Numbered body figures need a stable JATS ID and one JATS graphic. The
  builder looks for a unique PDF caption beginning with the figure label
  and an isolated image immediately above it. The crop uses the PDF image
  bounds and omits the caption. Vector-only and separate multipanel
  placements require manual handling.
- `skipped` records eligibility and ambiguity decisions. Inline math,
  tables, equations without supported numbers, and crops spanning pages
  are outside the builder's scope.

The geometry is specific to this PLOS pilot. A label can be misidentified or
a crop can omit or include visual marks even when the heuristic passes.
`preview_ids` selects the first proposed crop per article in source order,
with up to six per kind. The local `preview.png` contact sheet shows that
subset. Compare a proposed crop to its labeled PDF page and corresponding
JATS element to verify the identity and its visible boundaries. Each
proposal remains `unreviewed` until separately adjudicated. Keep review
decisions with the frozen manifest hash and proposal ID.

## Pilot boundary review

Independent machine review by GPT-6.2 Sol of the first manifest's 12 preview
crops accepted 11 and rejected one display equation, `pone.0318157.e503`.
The lower hook of its right brace crossed the crop boundary. The first manifest contained
93 display equation proposals, 32 figure proposals, and 666 skips. Its
SHA-256 is
`579e4587ef7fac95a18d3b059a7c2672e069f220de367873113d5b7294230e41`.

The revised builder renders a narrow band around each proposed equation
crop on the same pixel grid. It skips an equation when dark pixels on the
inside of an edge touch dark pixels just outside that edge. The revised
manifest contains 92 display equation proposals, 32 figure proposals, and
667 skips. In a second independent machine review, GPT-6.2 Sol verified that
the source pins and the 11 retained preview records and crops were identical.
The reviewer accepted `pone.0318157.e504` after visual comparison as the
replacement for the rejected crop. All 12 were accepted for source-preview
use only. Neither review conferred human clearance or gold status. The
revised manifest SHA-256 is
`84fbe41abd081881e15860bb42d9e2b71e82bdc3819b97ffc09c5cb7b02bd810`.
