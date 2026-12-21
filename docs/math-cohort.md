# Publisher JATS math cohort

The cohort contains the four publisher JATS articles listed in the pilot JATS
inventory and the previously reviewed PLOS ONE article. Each source
`inline-formula` or `disp-formula` in the JATS body contributes one obligation.
The report publishes article IDs, input hashes, and outcome counts by converter
and formula role. Each role's formula count is the denominator for every axis.

The four additional articles use the opt-in objective matcher. Inline math
requires unique bracketing prose in one EPUB block. If two inline obligations
claim overlapping content, both automatic judgments remain unresolved. Display
math uses an exact unique formula ID on a scorable EPUB element or unique JATS
paragraph anchors bounding one EPUB sibling block between two EPUB paragraphs.
The label is removed only when the exact source label appears as a trailing
whitespace-delimited suffix. Displays without these signals stay unresolved.
The same display block cannot receive automatic credit for two obligations.

Matching ordered glyphs and matching script roles are separate results. A clear
image-only gap fails the selectable glyph check. SVG with text and native
MathML require reader-copy evidence. Markup comparisons leave rendered visual
fidelity and mathematical meaning unresolved. For the previously reviewed
article, SHA-256-pinned reviews retain their original judgments and the report
counts the number of reviewed formulas. The public report omits excerpts,
review evidence, EPUB locations, and private paths. The reviewed and objective
evidence differ in coverage across articles, so read unresolved counts
alongside passes and failures. There is no composite score.

```sh
python -m scripts.math_cohort \
  --pilot work/pilot50 \
  --manifest work/pilot50/main/frozen.json \
  --freeze-sha256 739a5e3c47a893773be93c95142a9560b954cc44f4aa0d0ab173f80735aec238 \
  --reviews work/first5/math-reviews.json \
  --out math50.json
```

The run checks the four publisher XML files against the frozen manifest and
the generated EPUBs against their conversion ledger rows. Each ledger row
must refer to the frozen source PDF. It checks the original article, both
original EPUBs, and the review file against `docs/five-math.json`. The optional
`--objective` flag on `python -m reflowbench math-quality` enables the expanded
matcher for an individual pair. The historical content run uses its existing
scoring rules.
