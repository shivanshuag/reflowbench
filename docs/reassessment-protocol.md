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
