# Ground truth for editorial evaluation

The reference is an independent description of the source and its intended
reflow. Freeze it before examining either converter output. One source can
support several editorial profiles with different legitimate reading orders or
treatments of document furniture. Each comparison uses one fixed profile for
both sides.

## Evidence and approval

Keep the following layers independently versioned and linked by stable IDs.

| Layer | Record |
|---|---|
| Source | Document identity, permitted-use scope, exact PDF hash when applicable, and source version |
| Transcription | Exact UTF-8 artifact and its own SHA-256, acquisition method, provenance tier, and disputed spans |
| Editorial intent | Source-anchored elements, dispositions, reasons, intended order, and references to supporting evidence |
| Structural and visual evidence | Heading hierarchy, note links, table relationships, diagrams, and rendered regions with their source anchors |
| Review | Reviewer identity, role, evidence inspected, policy version, decisions, unresolved issues, and approved artifact hashes |
| Run evidence | Converter and scorer versions, configuration and output hashes, explicit refusals, and per-layer results |

Use source PDF page and region anchors or independently acquired edition
evidence when reviewing interpretation. Preserve original disagreements.
A provenance tier describes acquisition. Approval requires a separate recorded
review against frozen artifacts. A sidecar tier claim and a successful text
gate confer no approval. Keep synthetic and model-draft evidence labeled
throughout reporting.

A sample starts with rights and sensitivity review, source hashing, then
independent transcription and editorial annotation. A reviewer checks the
source anchors, reading order, omissions and accessibility implications, and
records decisions. Freeze those artifacts and approvals before candidate evaluation.
Correct contested references by issuing a new artifact revision and re-running
both sides. Retain stable IDs for unchanged semantic elements and document
new IDs for splits or merges. Maintain results against the old revision for
traceability. An approval must name hashes for the profile and evidence it covers.

The [five-document semantic pilot](semantic-pilot.md) applies this process to
source-anchored notes, headings, navigation, and reading order.

## Text-only v1 interface

```sh
python -m reflowbench editorial --reference reference.txt --annotations editorial-plan.json \
  --baseline before.epub --candidate after.epub --out work/editorial-check --gate
```

Use the reference and EPUBs from a pair record. Pass an explicit `-` for
either refusal, corresponding to a null EPUB in the pair manifest.
The [v1 schema](../reflowbench/schemas/editorial.schema.json) defines fields
and disposition-specific properties. `source_sha256` hashes the exact
transcription bytes, including line endings. A PDF-bound plan also supplies
`pdf_sha256` for the original PDF bytes and a `page` and `bbox` on every element.
Pass `--pdf source.pdf` and install the `review` extra to verify this binding.
Pages are one-based and checked against the PDF page count. Boxes use
`[x0, y0, x1, y1]` with a top-left origin and coordinates normalized to the
page width and height. A box locates claimed evidence for review. The evaluator
checks its coordinate range and area. It does not verify the visible passage
inside it. Use unbound text-only plans for transcriptions without a PDF binding.
Duplicate JSON keys are rejected, and the JSON report records the hash of
the exact annotation file bytes. Spans use half-open Unicode code point offsets into the decoded
transcription, without a BOM. The loader additionally checks the digest,
unique IDs, full contiguous coverage, whitespace boundaries, substantive
text and reasons, valid relocation anchors, and a nonempty target.

Each span has an `id`, `start`, `end`, and `disposition`. A span may
`retain` its source order, `exclude` with a reason, or `relocate` after a
retained ID or at the beginning with `"after": null`. Multiple relocations
to the same anchor preserve source order. Both `visual` and `needs-review`
require reasons and block a text-gate pass.

The evaluator derives the same target for both EPUBs. It reports raw
transcription agreement separately from editorial agreement. Element evidence
uses exact, NFC and whitespace-normalized phrases in logical spine DOM text,
and records normalized offsets. Repeated identical phrases of one required
kind are consumed in target order when multiplicity is exact. Overlapping
matches and collisions between required and excluded phrases can require
review. Exact excluded phrases are reported as leaks. Candidate text outside
credited spans also requires review because it can include altered remnants.

Gate exit codes are 0 for pass, 1 for evaluation error, 2 for a detected
regression, and 3 for review. With the gate disabled, successful evaluation
writes reports and returns 0. A pass requires full candidate coverage in the
intended order, no candidate exclusions or unexplained text, and sufficient
evidence on both sides. The JSON report carries reference and output hashes,
target order, source spans, per-side evidence, and decisions. Markdown shows
the metrics and per-element results. Output covers logical DOM text.
Rendered visibility, OCR, meaningful image alternatives, structural quality,
and authenticity of repeated text remain outside the scope of this proof of
concept.

Existing [structural annotations](annotations.md) continue to describe
probes for pair comparisons. Use the editorial plan alongside those probes.
Relating element IDs to separately reviewed structure and visual annotations
is an extension point. Keep the evaluator local to experimental runs until
review and publication practices are in place.

## Sensitive content and redactions

Only use material cleared for the working environment. Treat reports as
derivatives of their inputs. The JSON includes source and output strings,
including excluded content. An exclusion is an editorial direction only.
For a redacted release, establish an independently reviewed release reference
from authorized visible material. Verify redactions throughout derivative
text, metadata, assets, and published reports. Never reconstruct masked
content, copy hidden text beneath redactions, or record sensitive strings or
guessable value hashes in a public sidecar. Keep authorized originals and
their review records within the restricted evidence environment.

## Draft packs from existing page annotations

From the checkout with the `review` extra installed, assemble local drafts with

```sh
python -m scripts.build_editorial_drafts --input path/to/source-packs --output work/drafts
```

Each input pack is a directory named for its document ID with a one-record
`candidate.jsonl`, `source.pdf`, and `pages/<number>.json` and
`pages/<number>.png` files for every PDF page. The builder checks PDF and
render digests, reconstructs the transcription in page and region order,
and validates the plan against the PDF. Supply `--ledger pilot-ledger.json`
to also check the prior transcription and annotation hashes for listed
documents. The builder records absence from a supplied ledger in the evidence.

To propose editorial decisions, pass `--profiles profiles.json` with a
mapping keyed by document ID. Each profile may contain an `elements` map
keyed by region ID. For example, an `elements` entry for `p002-r005` can
specify `{"disposition": "exclude", "reason": "Print folio"}`. Region IDs
use one-based page and region numbers in the existing pack. Disposition fields
follow the v1 schema. An optional `visual_obligation` string records a
source-anchored obligation in the evidence. An unresolved page requires an
explicit `needs-review` decision. Profiles can also provide `rationales`,
`limitations`, and additional `visual_obligations` with page, box and
obligation fields.

Each output directory contains `reference.txt`, `plan.json` and
`evidence.json`. The original PDF stays with the input pack. The builder
retains existing text by default and flags figures and tables for visual
review. Textless visual regions appear in the evidence. The output tier is
`model-draft`, with no approval. Review the actual source, transcription,
reading order, rights and accessibility before treating the pack as ground
truth or publishing any derivative.
