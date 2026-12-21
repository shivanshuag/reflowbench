# Visual source review and freeze

The proposal manifest lists possible source PDF crops for JATS display equations
and figures. The validator checks proposal identity against the pinned JATS XML and
reproduces the crop PNG from the pinned PDF. The two file hashes come from
[the source draft pilot](source-draft-pilot.json). Crop verification alone cannot
establish that a PDF region depicts the named JATS item.

Install the review extra and use the PyMuPDF version recorded in the manifest.
From the repository root, with the source files and manifest saved locally:

```sh
python -m reflowbench.visual_freeze sheet \
  --manifest work/source/manifest.json \
  --pdf-dir work/pdfs \
  --xml-dir work/xml \
  --output work/review.html
```

An independent reviewer opens the local HTML file and inspects each selected
crop beside its full source PDF page. Confirm its visual identity, that the
bounds include the complete intended content, and that nearby content does not
compromise the crop. Record accept, reject, or uncertain, a reason, and any
uncertainty per item. Enter “None” if there is no uncertainty. Enter a reviewer
name and affirm the inspection statement before exporting the decision JSON.
The sign-off records an assertion by the reviewer.

Save the downloaded decision file locally and freeze the reviewed selection:

```sh
python -m reflowbench.visual_freeze freeze \
  --manifest work/source/manifest.json \
  --pdf-dir work/pdfs \
  --xml-dir work/xml \
  --decisions work/visual-decisions.json \
  --output work/frozen.json
```

Both commands validate every proposal before processing the preview selection.
Use the same source arguments with `validate` to run just the machine checks.
The freeze binds the policy version, manifest, pilot pins, crop hashes, and
decision file. Rejected and uncertain decisions remain visible in the record.
Keep these files with the source inputs so a future reader can reproduce the
check. Only the listed preview items receive decisions. Acceptance records
approval of source evidence for the named item.

The sheet exports `reviewer_kind: human`. An independent machine reviewer can
submit the same JSON shape with `reviewer_kind: machine` and its own reviewer
identifier. The freeze preserves that distinction and the reviewer’s recorded
attestation. The attestation is a plain statement attached to the decision file.

For a programmatic decision file, copy `policy_version`, `manifest_sha256`, and
`pilot_sha256` from the `validate` output. Add `reviewer`, `reviewer_kind`,
`attestation`, and `items`. The attestation reads “I independently inspected the
source page and crop for each item.” Each entry in `items` carries
`candidate_id`, `source_id`, `crop_sha256`, `decision`, `reason`, and
`uncertainty`. Use the proposal’s `sha256` as `crop_sha256`.
