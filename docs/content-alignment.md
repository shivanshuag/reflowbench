# Content-aware five-document comparison

The [source-free report](content-pilot.json) uses the five frozen source bundles,
the same nine EPUBs and one refusal as the [editorial pilot](five-pilot.md), and
the [pinned display and inline math review](five-math.json). This remains an
exploratory evaluation of model-reviewed reference material. Both converters'
outputs were available before this diagnostic was designed.

The published five-document report was generated at revision `94664ec`.
Current runs include the alignment and reading-order refinements below.

## Reading the report

- The text target uses retained and relocated units in editorial order. Source
  evidence routes display formulas and structured table rows to separate axes.
  Explicitly annotated table row spans use the same routing. Captions stay in
  the text target. Text
  uses NFC and collapsed whitespace, preserving case, punctuation, scripts and
  glyph distinctions. Unit boundaries come from the frozen plans.
- Matched character error rate divides within-span character edits by reference
  characters in matched units. This measures fidelity where alignment succeeds.
  Unit and character coverage use the entire routed text target. Unresolved
  units include ambiguous repeats, discontinuous or heavily changed
  passages, and passages with insufficient selectable evidence. The aligner
  can match a contiguous passage across reflowed boundaries when its
  non-whitespace characters agree. It preserves conventional word edges for
  space-delimited text and permits internal edges for longer units in scripts
  such as Japanese and Thai. Whitespace edits still count toward character
  error rate. Whitespace-equivalent occurrences must agree with expected
  multiplicity before receiving credit. Refused units have their own
  count and still contribute to the coverage denominator.
- The intersection repeats the matched character edit calculation on the same
  source units for both converters. It also compares inversions using the same
  within-document anchor pairs on each side. Read the character and unit denominators
  alongside the overall coverage. In the all-input bin the refused document
  contributes zero common matches. In the paired bin only documents where both
  converters returned EPUBs contribute.
- Unassigned ranges are trimmed gaps between matches in normalized output.
  They can contain furniture, semantic material handled on another axis, added
  text, or source text the aligner could not assign. Exact duplicate output
  characters count the union of output positions in surplus exact unit
  occurrences. Expected multiplicity counts all occurrences in the eligible
  target, including inside longer source units. Treat this as a review signal.
  Legitimate repetition from excluded material can contribute, and the signal
  can share characters with unassigned and matched text.
- Reading order compares each pair of anchored units against editorial order.
  Inversion rates use anchored pairs within documents. Repeated units can
  contribute to text coverage when each has a distinct occurrence. Units with
  the same non-whitespace text contribute no order pairs because positional
  pairing cannot establish individual identities.
- Token inventory compares whitespace-token multisets of the whole legacy
  editorial target and EPUB text. It preserves repetitions, case and
  punctuation. The overlap measures inventory only. It does not measure word
  accuracy, reading order, layout, math fidelity, or CJK segmentation.
- Math, table and visual axes use separately scoped source obligations. Paired
  and all-input rollups count passes, failures and unresolved evidence by axis.
  The reviewed display math results use recorded rendering evidence, while the
  pinned inline subset is verified as a diagnostic. See
  [math quality](math-quality.md) for axis definitions and selection limits.
- Legacy scores are reproduced using the existing global raw and editorial
  comparisons. Those all-input totals count a refusal as deletion of the full
  reference. A ratio with a zero denominator is serialized as `null`.

## Reproduce

Run from the repository root in the benchmark Python environment with the local
frozen artifacts. Choose new paths for `--out` and `--public`.

```sh
python -m scripts.content_run \
  --packs work/first5 \
  --pdfs work/review-02/candidates/pdfs \
  --publisher work/source-01 \
  --manifest work/first5/frozen-manifest.json \
  --baseline work/first5/calibre \
  --candidate work/first5/vermicell \
  --math-reviews work/first5/math-reviews.json \
  --out work/content05 \
  --public work/content05-public.json
```

The runner verifies bundle and output fingerprints against the editorial pilot,
including the refusal artifacts. It reruns the legacy metrics and recomputes the
JATS math diagnostic with the reviewed decisions applied. It verifies the
formula counts and axis totals against the pinned report. Math scoring is
limited to the PLOS JATS document covered by that pin. The runner also accepts
a different frozen bundle count when the manifest, the legacy comparison
passed with `--pilot`, and its all-input document total agree. No converters
or browsers are run.

The output directory contains a copy of the public summary in `summary.json`.
Each document's `alignment.json` also contains reference units, normalized EPUB
text, matched offsets and methods, unresolved IDs, unassigned ranges, and math
details where applicable. Offsets are half-open Unicode character ranges in
the normalized text. Keep the per-document files local.
