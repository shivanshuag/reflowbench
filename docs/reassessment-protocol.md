# Rechecking changed decisions

The [25 PDF comparison](fresh25.md) exposed two false alarms and five unknowns
during a review of 17 cases. Those cases now belong to development. Keep the
original evidence, including scores that disagree with the review. Rebuild
the source references and verify the archived EPUB hashes before reusing them.

## Round 51 · Recover evidence

Run the original and revised checks on the same artifacts. Compare prose
passages by source ID and inline formulas by occurrence. Require identical
inventories. Report each changed decision, its direction and the reason.
Keep paragraph flow independent of text preservation. A recovered word
across a paragraph boundary does not repair the paragraph in the EPUB.

Check all 17 prior judgments. Keep an explicit count of unresolved cases.
Test new rules with different words, symbols, languages and layouts. Include
damage alongside equivalent representations. Never select behavior using a
publisher, converter, document name or known answer.

For tables, distinguish cell content and table structure from the mere
presence of text or an image. For figures, separate artwork from caption
evidence. Publish the source inventory, eligible subset and reasons for
abstaining. A caption alone cannot verify the artwork.

## Round 52 · Check transfer

Replay the revised checks on the earlier 20 PDF comparison as a regression
check. Both cohorts have been used in development. Neither is an unseen
corpus. Retain the first new outcomes before investigating disagreements.

For an additional inspection of changed decisions, exclude the original
17 cases. Group changes by content type, old verdict and new verdict across
converters. Select the lowest SHA-256 digest per group of the UTF-8 string
`rb52|axis|tool|document_id|obligation_id`, using `prose` or `inline_math`.
Use the [review criteria](fresh25-protocol.md) on the source page and
corresponding EPUB passage. Preserve difficult or inconclusive draws.
Report results as spot checks. Never extrapolate accuracy from the sample.

If a rule introduces a wrong decision, retain the first result, narrow the
rule or withhold that change, and add a counterexample before rerunning.
Continue with the largest unresolved source of misleading scores. Periodically
recheck whether the results explain the experience of reading the EPUB.

## Round 55 · Reconcile the reports

An independent recount verified the 95 resolved unknowns in the newer cohort
and five in the earlier cohort. Thirty-four failures became passes in the
newer cohort. These changes are separate from the 95. The review also
identified 117 uncompared source cells within mapped book tables.
Report unsupported cells as well as unsupported tables. A preserved sequence
of numeric rows does not establish their absolute positions when nonnumeric
rows intervene.

## Round 56 · Test on unused editions

Freeze the diagnostic code at `f5542e7` for the first evaluation. Select
previously unused editions from source evidence alone. Check normalized
identifiers, publisher links, DOI and PDF hashes against prior selections.
Include different scripts, dense inline notation, multi-column layouts,
multi-level table headers and similar neighboring tables. Record the publisher,
reference method, exclusions and source digests before running any converter.
Keep the first outcomes even if the coverage is low.

Within each axis, draw one example per populated before/after verdict pair
across tools, including unchanged verdicts. Use the lowest SHA-256 of
`rb56|axis|tool|document_id|obligation_id` in UTF-8. For tables and figures
use the source object ID and group by the final diagnostic status, including
abstentions. Record script, publisher and layout coverage of the draw.
Report empty groups and do not replace hard examples. Do not show tool
names or scores to reviewers until their labels are recorded. Keep source
pixels and converter outputs local and report disagreements before tuning.
