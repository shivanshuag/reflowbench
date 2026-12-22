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

## Fair comparisons after Round 56

ReflowBench and Vermicell share a maintainer. Apply the same evidence
requirements to every converter. A change in rank or a higher pass rate
for any tool is never a reason to adopt a rule.

1. Before conversion, freeze the sources, eligibility rules, converter
   configurations, checks and sampling method. Keep refusals, errors,
   timeouts and empty outputs in the record. Disclose which tools use a
   shared writer and which return their own EPUB.
2. Report both the full attempt set and the intersection of returned
   outputs. For each, show how many items passed, failed, remained
   unknown or were unavailable. Publish both equal-document and pooled
   rates with their denominators. Do not select a weighting after seeing
   who leads. Keep text, flow, math, tables and figures separate.
3. Judge the same bytes identically regardless of tool label. Use the
   same matching rules, uncertainty thresholds and controls for every
   tool. A converter's private diagnostics may explain a failure after
   scoring. They cannot excuse missing content or supply reference text.
4. Treat a cohort as development material once it informs a proposed
   change. Save the original scores. Report any supplementary evidence
   separately, including zero results and cases where automated and
   independent assessments disagree. A plausible match still needs
   verification.
5. Before adopting new scoring behavior, freeze it and test unused
   editions from other publishers, scripts and layouts. Draw blinded
   checks across tools, changed and unchanged outcomes, and abstentions.
   Report false alarms and missed defects by tool and document type.
   Exercise valid alternatives and deliberate damage, including label
   swaps. If coverage is insufficient, keep the check experimental.
6. Record verified converter defects with the version, source locator,
   observed output and a regression control. Keep unresolved suspicions
   separate. A detailed [Vermicell issue log](vermicell-findings.md)
   serves maintenance and has no role in calculating comparative scores.
