# Equation fidelity diagnostic

Run the diagnostic on an EPUB and the corresponding version 1 math evidence
from `reflowbench.math_evidence`.

```sh
python -m reflowbench.equations book.epub work/alignment-01/math/candidate.json --output report.json
```

Omit `--output` to write JSON to stdout. The CLI exits successfully when it
writes a report. Read the report's `status` for `pass`, `fail`, or `review`.
A failure takes precedence over review in the overall status. The report
contains individual source formulas and groups, unbound EPUB candidates, and
an inventory of unlabelled visuals. Counts include one review finding for the
unlabelled inventory when it is nonempty.

The evidence builder verifies the source JATS digest and article identity
against the pilot inventory. Choose the evidence file for the EPUB under
evaluation. The diagnostic carries forward the candidate ID and JATS digest.
It has no independent authority to authenticate an EPUB's source identity or
to promote evidence to a gold annotation.

The diagnostic follows the EPUB spine and compares native presentation MathML
with the source tree. It preserves script slots, cell and row order, token
content, meaningful attributes, and group boundaries. It ignores formatting
whitespace between elements, redundant row or unstyled style wrappers where
the surrounding expression implies a row, and MathML semantics annotations
when the presentation branch is supported. It checks MathML's `display`
attribute, recognised inline/block markers, and native MathML's inline default.
Stylesheets, rendered geometry, operator equivalence, and algebraic
simplification are outside this comparison.

An EPUB can bind a formula or group by preserving its unique source ID or
using `data-source-path` with the exact evidence path. That binding applies
through enclosing elements. The diagnostic checks anchored equations' relative
order and their enclosing source groups. When there are no anchors and the
candidate sequence is entirely MathML, it can compare formulas in spine
order. A shorter identifiable sequence produces missing findings when the
entire source has MathML and there are no competing visual candidates.
Spine order alone gives no location relative to prose. Plain text, custom
markup, and mixed or unlabelled visual outputs can leave coverage unresolved.

An image can also bind by an exact source ID in its alt text or filename
stem. Equation markers such as `data-kind="equation"` identify candidates
without asserting their source positions. A compared image must reference a
nonempty local manifest image asset. A trusted `sha256` field on a source
formula's `graphics` entry pins the exact image bytes. An optional
`pixel_sha256` pins the SHA-256 of the ASCII prefix
`<width>x<height>:RGBA` plus one NUL byte followed by the decoded RGBA bytes
in row-major order. Pixel comparison uses Pillow if available. Attach pins
only from independently verified source assets. Current generated JATS
evidence supplies references without these pins. Alt text alone leaves
fidelity unresolved, as do unpinned assets, image fragments, adaptive sources,
and unsupported representations.

The diagnostic also makes provisional display equation links when a single
source formula has a numbered label such as `(1)` and a single EPUB image has
alt text starting with `Equation (1):`. It reports the number of provisional
links, their relative order, and whether each image references a local
manifest asset. Repeated labels are ambiguous and produce no provisional link.
A label link leaves visual fidelity unresolved even if order and asset
reference checks succeed.
