# Local ground-truth review

Prepare a review pack from a PDF downloaded from the [candidate catalog](catalog.md).
The pack contains verification metadata, the original bytes, one rendered PNG per
physical page and one JSON annotation file per page. PyMuPDF is an optional
dependency for rendering and validation. Use the same PyMuPDF version throughout
a pack's review to reproduce the page renders.

```sh
python -m pip install '.[review]'
python -m reflowbench catalog fetch corpus/catalog/books.jsonl \
  --id sbc-0087-ar-en --out work/candidates
python -m reflowbench annotations prepare corpus/catalog/books.jsonl \
  --id sbc-0087-ar-en --pdf work/candidates/pdfs/sbc-0087-ar-en.pdf \
  --out work/review
```

In each `pages/1.json`, `pages/2.json` and subsequent physical page file,
transcribe the page in reading order and mark regions. Keep transcription line
breaks where they carry meaning. The coordinates use the top-left origin of the
rendered image, normalized to its full width and height. Keep any ambiguity in
`unresolved` until reviewers resolve it. A model draft requires the same
independent human review as any other draft.

```json
{
  "status": "text",
  "reason": "",
  "transcription": "Example heading\nExample paragraph.",
  "regions": [
    {"kind": "heading", "bbox": [0.08, 0.1, 0.72, 0.18], "text": "Example heading"},
    {"kind": "body", "bbox": [0.08, 0.21, 0.78, 0.38]}
  ],
  "unresolved": []
}
```

This excerpt omits the prefilled page and digest fields, which should stay in
each file. Other region kinds include `caption`, `figure`, `table`,
`equation`, `sidebar`, `header`, `footer`, `footnote` and `other`.
A text page requires a nonblank transcription and at least one region. For a
genuinely blank or illustration-only page, set `status` to `no-text`, leave the
transcription empty and include the reason. Both reviewers must approve that
status. A document with no transcribed pages cannot be promoted.

Each of two distinct human reviewers independently compares each rendered
page to its transcription and regions, computes the current digest, and
records approval only for the digest they reviewed.

```sh
python -m reflowbench annotations digest work/review --page 1
python -m reflowbench annotations approve work/review --page 1 \
  --reviewer reviewer-a --digest "$REVIEWED_DIGEST"
```

Set `REVIEWED_DIGEST` to the digest from the review, and use your own stable
personal identifier. Repeat for every page with each reviewer. The records
are local attestations and the command does not authenticate reviewer identity
or independently verify sign-off. Reviewers should preserve and exchange
records through their chosen trusted review channel. An edit invalidates prior
approvals for that page. Remove the stale records and repeat independent review.
Serialize transcription edits and final approval so each reviewer sees a
stable draft. The tool performs no network upload or automated approval.

```sh
python -m reflowbench annotations validate work/review
python -m reflowbench annotations promote work/review --out work/reviewed
python -m reflowbench registry validate work/reviewed/manifest.jsonl
```

Promotion rechecks source bytes, page coverage, rendered images and approvals.
It joins transcriptions in physical page order and promotes labeled headings
and captions into the registry truth. The other regions stay in the review
pack for inspection. Keep the pack with the resulting registry corpus as its
review record.

## Model-draft pilot scoring

For exploratory scoring, complete the annotations in each model-transcribed
pack and export them to a fresh directory. Supply the identifier of the model
that transcribed the packs.

```sh
python -m reflowbench annotations pilot work/draft-a work/draft-b \
  --model MODEL_IDENTIFIER --out work/pilot
python -m reflowbench registry validate work/pilot/manifest.jsonl
```

The export verifies the source PDF, rendered page images and annotations.
Every page needs a completed transcription or a documented `no-text` status,
with no unresolved items and at least one scorable page per document. Use
distinct candidate IDs and source PDFs. Pilot packs must have no human approval
records. All manifest rows and their downstream comparison facets use the
`model-draft` tier. Interpret pilot scores as agreement with model-generated
references. For reviewed ground truth, follow the human approval workflow above.

Keep the input packs with `pilot-ledger.json`. The ledger records the model
identifier supplied on the command line and SHA-256 digests of the manifest,
each source PDF and exported reference, and each page image and annotation.
An annotation digest is the value printed by `annotations digest`.

## Local review sheet

Generate a standalone HTML file to inspect source pages and the current
transcriptions side by side, including incomplete drafts.

```sh
python -m reflowbench annotations preview work/draft-a --out work/draft-a.html
```

Open the file locally in a browser. Each page shows its status and unresolved
items, with an expandable list of regions. The file embeds the source page
images and requires no network access. Use the approval commands separately
after independently reviewing the current page digest.
