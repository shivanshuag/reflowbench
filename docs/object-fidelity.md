# Reviewed object fidelity

The [25-document pilot](pilot25.md#rendered-tables-and-figures) reports completed
model reviews of tables and figures. The [public JSON](objects25.json) includes
all-input and paired counts, along with per-document hashes and outcomes.

Score a single conversion against frozen visual evidence.

```sh
python -m reflowbench.object_fidelity source.pdf evidence.json output.epub review.json
```

The review is optional. Use `-` for the EPUB path if conversion produced no artifact. The API exposes `score_object_fidelity(pdf, evidence, epub, review=None)` and `compare_object_fidelity(pdf, evidence, reference_epub, candidate_epub, reference_review=None, candidate_review=None)`. Use `None` for absent EPUBs. Supply one score per evidence pack for a given converter to `aggregate_object_fidelity(results)`.

## Review file

The top-level `pdf_sha256`, `evidence_sha256` and `epub_sha256` fields pin the exact file bytes. Set `epub_sha256` to null for an absent EPUB. The PDF must also match the PDF digest recorded in the evidence. Set `reviewer_type` to `model` or `human` and put one row per assessed obligation in `assessments`.

```json
{
  "obligation_index": 0,
  "status": "reviewed",
  "evidence": "PDF page 1 versus EPUB spine item 2, rendered table and markup",
  "rendered_review": true,
  "coverage": true,
  "visual_legibility": true,
  "native_markup": true,
  "accessibility": false
}
```

`obligation_index` is zero-based in `evidence.visual_obligations`. Every entry counts once, including entries with no ID and entries sharing an ID. The row's `evidence` string must give a locator or rationale. Record a conversion refusal with `status: "refused"`, a reason, and blank or null ratings. A missing row counts as missing, including when no review is supplied. An omitted or null dimension counts as unassessed. A true or false value records an observed pass or failure. Use `"not_applicable"` for a dimension that does not apply to the source obligation.

- Tables (`table` or `table-wrap`) have independent ratings for `coverage` (corresponding object is present), `visual_legibility` (readable rendered result), `cell_content` (data and labels), `relationships` (row, column, group and header associations), `native_markup` (semantic table encoding), and `accessibility` (programmatic access to the data and relationships).
- Figures (`figure` or `fig`) have independent ratings for `coverage`, `visual_fidelity` (rendered content and its source relationships), `association` (caption and reading-context linkage), and `accessible_equivalent` (an associated alternative that conveys the source information the evidence requires).
- Remaining kinds have `coverage` and `visual_fidelity`.

Coverage passes when the obligation’s complete corresponding object inventory is present,
including required panels or constituent objects. A partial inventory fails coverage.
Judge legibility, substantive visual fidelity, and placement or association on their
respective dimensions. Use an unassessed rating when the available evidence cannot
establish an outcome.

Only set `rendered_review` when the reviewer checked both the source visual and the rendered output for the obligation. A boolean rating for visual legibility or visual fidelity requires this flag. Package or markup inspection can inform structural and accessibility ratings. The presence of an image, caption, native table, or alt attribute alone does not establish visual fidelity or a sufficient accessible equivalent.

## Paired pilot

```sh
python -m scripts.object_pilot --root work/pilot25 \
  --pdfs work/review-02/candidates/pdfs --ids work/pilot25/ids \
  > work/pilot25/object-result.json
```

The pilot reads `packs/ID/evidence.json` and `objects/{calibre,vermicell}/ID.json` under the pilot root and checks both converters' output or refusal declarations. Supply a smaller IDs file to run a subset. The pilot requires an explicit assessment for each obligation, even when the dimension ratings are unassessed. It requires refused rows for refused conversions and reviewed rows for returned EPUBs.

The emitted JSON includes SHA-256 pins, separate counts for model and human reviews, rendered and non-rendered review counts, and separate outcome counts for each dimension. Pilot documents are keyed by catalog ID. The paired totals include documents for which both converters returned an EPUB. All totals include refused conversions and their denominators. The output omits source excerpts, filenames and review locators.
