# Independent review protocol for the next 25 PDFs

## Before conversion

Choose new inputs using source evidence alone. Record the candidate provenance,
publisher, PDF and source hashes, reference counts and exclusions. Require 25
different PDFs from at least ten publishers. Check for overlap with earlier
catalogs and experiments. Record the editions and distinguish publisher names
from journal titles. A document may have several descriptive tags.

Use the publisher’s text or mathematics and the corresponding PDF for reference
construction. Report only the measured obligations. Having a table or an image
in the PDF does not imply that its structure or pixels have been verified.

Commit the references or their reproducible hashes, scoring implementation and
sample rule before launching converters. Keep the first results. Count refusals,
errors and unknowns separately. Compare the three converters on common inputs
as well as on all attempted inputs. A change in the number of decisions measures
coverage. It does not, by itself, measure accuracy.

## Independent spot checks

Draw one example per nonempty combination of converter, content type (prose or
inline formula) and machine verdict (pass, fail or unknown) using a deterministic
rule. Use all drawn examples, including those that prove hard to review. Do not
choose a more convenient example to replace one that cannot be read.

Review the PDF page and the matching EPUB content in context. Withhold the
machine verdict and converter label until recording decisions. Layout can still
reveal the tool. Record whether the material is preserved, damaged or unclear.

- For a prose passage, check the words in order, including numbers, case and
  punctuation. Ignore purely discretionary line wrapping. Record paragraph
  splits separately from content damage.
- For math, check the symbols, operands, signs, script attachment, grouping
  and position. Equivalent typography is acceptable when the evidence supports
  it. A meaningful distinction such as vector versus scalar must survive.
- If the page is ambiguous, the excerpt is inadequate, or the expected location
  cannot be identified independently, mark the case unclear.

A machine failure on preserved content is a false alarm. A machine pass on
damaged content is a miss. Report both counts and the number of reviewed
failures or passes with determinate labels. Separately report false positives
among reviewed intact examples and false negatives among reviewed damaged
examples. Exclude machine abstentions from those rates and tabulate them
separately. A zero denominator means unavailable. The deliberately stratified
sample is small and unweighted. Its rates cannot estimate corpus-wide accuracy.

## Holdout discipline

Do not tune on these outputs or use manual findings to overwrite the first
scores. Any later rerun after a rule change is development evidence. Document
converter defects separately. Publish identifiers, evidence summaries and
counts. Keep converter files and review images local.
