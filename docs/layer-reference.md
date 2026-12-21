# Six-layer reference

The layer review extends the frozen semantic graph with claims grounded in the visible PDF. It records what stayed faithful to the source, what the reference treats as content, and which transformations or rendering forms the adjudicated evidence permits. The frozen semantic data stays under its existing manifest.

| Layer | Scope |
| --- | --- |
| Source | Byte identity, page count, visible evidence and locators |
| Content | Canonical text, symbols, mathematical expressions and objects |
| Structure | Reading order, headings, lists, notes, links and other relationships |
| Editorial | Inclusion, exclusion, repetition, and documented differences between the visible source and canonical content |
| Presentation | Typography, visibility, permitted rendering forms and reflow constraints |
| Verification | Independent observations, provenance pins, discrepancy handling, and eligibility for evaluation |

## Inputs and stages

Use UTF-8 JSON per cohort ID in `author/`, `blind/`, `final/`, and `decisions/`. The cohort in `ids` must match the semantic freeze. Every report pins the PDF digest and gives at least one observation on every page. Author and final reports also pin the frozen final graph. Independent reviewers record page-level observations and inventory against the visible PDF before access to the author report. Role names and byte-level seals record the workflow. They cannot prove that reviewers worked independently.

Run these commands from the repository root.

```sh
python -m reflowbench.layer_reference seal --root work/layers5 --semantic-root work/semantic5 --pdf-root work/review-02/candidates/pdfs --packs-root work/pilot50/packs --author AUTHOR --blind-reviewer REVIEWER
python -m reflowbench.layer_reference freeze --root work/layers5 --semantic-root work/semantic5 --pdf-root work/review-02/candidates/pdfs --packs-root work/pilot50/packs
python -m reflowbench.layer_reference verify --root work/layers5 --semantic-root work/semantic5 --pdf-root work/review-02/candidates/pdfs --packs-root work/pilot50/packs
```

Seal the author and blind reports before adjudication. The distinct adjudicator reconciles the two reports, records their decisions, and binds the final report to the seal. Freeze and verify revalidate all inputs against the frozen semantic reference. Existing manifests are created exclusively.

## Reports

All reports carry `version: 1`, `id`, `pdf_sha256`, and `pages` with one row per one-based page. Each page row has `page` and a nonempty `observations` list. The category map covers text, order, repetition, visibility, math, tables, figures, crossrefs, typography, lists, navigation, notes, headings, language, accessibility, metadata, reflow, and special. Each row gives its status and an evidence-based `basis`.

- `verified` records affirmative observations. The author and final reports cite graph nodes in `nodes`, including every relevant frozen node of directly corresponding kinds for math, tables, figures, lists, notes, and headings. The blind report supplies independent inventory items.
- `not_applicable` records a reviewed absence or inapplicability and explains how that was established. Its author and final node lists are empty. The blind inventory has no corresponding positive items.
- `unresolved` records a review with open questions. `not_reviewed` records missing review. Both carry a reason. The author and final node lists can record existing partial evidence.

Author and final reports also carry `graph_sha256`, `policies` keyed by every frozen node, `discrepancies`, and `relations`. Policies specify expected `occurrences`, allowed `transforms` and `representations`, `severity` (`minor`, `major`, or `critical`), and textual `constraints`. Excluded nodes have zero occurrences and allow only the excluded representation if a representation is listed. The vocabulary is defined by `TRANSFORMS` and `REPRESENTATIONS` in the validator. Each discrepancy has a unique `id`, page, node, visible evidence, layer, observed layer evidence, canonical value, and reason. Each relation links distinct graph nodes through `source` and `target` and names its `kind` and unique `id`. Callout kinds defined by `CALLOUT_TARGET_KINDS` also require a nonblank visible `label`, an included source node, and a target of the corresponding graph kind. Reports with a callout must review cross-references or mark that category incomplete.

Blind reports carry `items` with unique `id`, `kind`, one-based `page`, and human-readable `label`. An item can name a `category`. A kind that matches a category is also interpreted as its category when the category field is absent.

## Adjudication

The decision document includes `version`, `id`, `adjudicator`, `seal_sha256`, and `final_sha256`.

- `items` records one decision per blind item. Every decision gives a `reason`, an applicable `category` when the item does not identify one, and a `status` of `accepted`, `rejected`, or `deferred`. Accepted rows map to one or more same-page final graph `nodes` in that category.
- `categories` records an evidence-based `reason` for each category. Use `status: "resolved"` when reconciling a difference in report statuses or closing incomplete review. Use `status: "deferred"` for deliberate deferrals. Other decisions may use `status: "confirmed"` or omit status.
- `changes` records a `reason` per changed top-level field between the author and final reports. Category changes belong in `categories`.

A frozen manifest can contain blocked scopes. `blocked_categories` includes incomplete final reviews, deferred category decisions and deferred blind items. `semantic_deferred` carries inherited deferrals and prevents the whole document from being marked `resolved` even if all layer categories are closed. Consumers must check the status of the relevant scopes before evaluation. Discovery counts describe where author claims and adjudicated independent observations overlap. They carry no correctness or converter-fidelity score.

The [five-document layer pilot](layers5.md) integrates the frozen layer review
with pinned converter artifacts and component reports.
