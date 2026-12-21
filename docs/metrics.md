# Character fidelity

This benchmark measures the text a reader can select against a supplied reference.
It compares Unicode code points in logical reading order. The source of truth matters.
A PDF extractor can miss spaces, misorder columns, reverse runs, emit font encodings
or repeat running heads. In that case an error counts disagreement with the extractor.
A checked transcription is preferable when judging the correctness of a difficult page.

## Three views of the same text

| Counts | Comparison |
| --- | --- |
| `literal_ref_chars`, `literal_out_chars`, `literal_edits` | Every code point of the two input strings, including all line breaks, tabs, page separators and repeated spaces |
| `ref_chars`, `out_chars`, `edits` | Replace each run of Python Unicode whitespace with one ASCII space and trim outer whitespace. This is the main view. |
| `reflow_ref_chars`, `reflow_out_chars`, `reflow_edits` | Join word characters separated by a line-end hyphen, remove soft hyphens, collapse whitespace and apply NFC to both sides |

Reflow joins ASCII hyphen, U+2010 and U+00AD across exactly one LF or CRLF
with optional adjacent spaces or tabs. Blank lines and form feeds block joining.
Real compounds can lose a meaningful hyphen in this view. None of the views
folds case, expands compatibility ligatures or treats look-alike symbols as equal.
The literal comparison starts with the extracted strings. XML markup and file
encoding are outside its scope. One visible glyph may span several code points.

## Counting errors

One insertion, deletion or substitution costs one. Divide the sum of edits
by the sum of reference lengths in the same view to obtain character error rate.
Rates can exceed 100% when extra text dominates. An empty reference has no
defined rate. A missing output against a nonempty reference incurs one deletion
per reference character. For example, changing “10 kg” to “10kg” loses one of
five characters and gives a 20% main error rate.

The main alignment also reports `substitutions`, `deletions` and `insertions`.
Their sum is `edits`. Space replacements count on the side containing the
space in `missing_spaces` or `extra_spaces`. The stricter `joins` and `splits`
count a deleted or inserted space only when the adjacent alphanumeric code
points match on both sides. Tied optimal paths can give different breakdowns.
Use the same library version for both revisions.

With `--samples N`, each side can include the first N main alignment edits.
Offsets are zero-based code-point positions after whitespace collapse, in source
and output order. At a gap, the offset is the insertion point and the code point
is null. Code points are reversible, so keep samples private for sensitive text.

## Exact and bounded alignments

The native RapidFuzz implementation computes exact Levenshtein distances.
The default uses a single alignment for length products up to 48,000².
Above that budget, a long text is recursively split near unique, shared
32-character phrases. When no suitable anchor is found, the split bisects
both strings. Splitting stops at a length product of 8,192² or when one
side has fewer than 256 characters. Concatenating the edit paths gives a
valid transformation and an **upper bound** on the minimum error count.
A moved passage or a long insertion can shift later boundaries and inflate
the estimate. The differences between two bounds do not bound the true change.

`bounded`, `literal_bounded` and `reflow_bounded` flag this separately per view.
Equal strings and empty sides are exact at any length. Use `--exact` to
disallow subdivision. For unequal nonempty inputs this rejects a length product
above 256,000² in any view. Run exact comparisons on shorter checked excerpts
when a document exceeds this budget. The Python fallback for the native
library is refused because its alignment memory can grow quadratically.

## Inventory and order diagnostics

The main view counts occurrences in both inputs. For each value, the smaller
count is its matched count. Sum these minima for `matched_*`. Divide by
`ref_*` for recall or `out_*` for precision when the denominator is positive.
These counts remain exact on long texts. They do not depend on alignment.

- `missing_chars` and `extra_chars` measure inventory deficits and excesses,
  including spaces. A replacement can produce both. Excesses may reflect
  duplication, generated labels or transcription differences.
- `words` counts runs matched by Python Unicode `\w+`. These runs are not
  linguistic tokens in every language. `grams` counts all overlapping windows
  of five characters, including spaces. Reordering can leave inventories
  unchanged while breaking windows near the moved boundaries. The edit score
  also detects order changes inside repeated passages with identical windows.
- `digits`, `letters`, `symbols`, `math` and `punctuation` use Unicode
  categories Nd, L*, S*, Sm and P*. `marks` counts M* after canonical
  decomposition. `scripts` counts code points with a super or sub compatibility
  decomposition. Plain digits styled as exponents require structural checks.
- `rtl` covers bidirectional classes R, AL and AN. `cjk` groups Unicode names
  starting with CJK, HANGUL, HIRAGANA or KATAKANA followed by a space.
  These are diagnostics for selected characters. They cannot assess overall
  language correctness, visual direction or mathematical meaning.

Classes overlap. Do not sum their error counts to compute an overall score.

## Damage by character class

The main alignment also counts positional matches and edits for each character
class above and for all code points (`chars`). Each position belongs to at most
one alignment pair. Insertions before an intact run can shift its offsets while
the run still matches.

- `aligned_*` counts unchanged characters on the chosen edit path.
- `lost_*` counts source characters deleted or substituted.
- `added_*` counts output characters inserted or substituted.

For every class, aligned plus lost equals its source total. Aligned plus
added equals its output total. For example, changing “12” to “21” preserves
both digits by inventory but lowers the aligned digit count. Replacing “²”
with “³” loses one script character and adds one. For decomposed marks,
a change to a precomposed letter affects each mark on that letter. A change
from “é” to “e” followed by U+0301 preserves the mark inventory but changes
its alignment in the main view. NFC reconciles that spelling in the reflow view.

The bounded flag and tie ambiguity also apply to positional counts. A displaced
passage can lose alignment even if a human can locate every term elsewhere.
The counts describe the selected path and do not prove semantic corruption.

## Report subsets

The `all` aggregate includes explicit refusals as empty output. The `paired`
aggregate requires a nonblank reference and valid emitted EPUBs on both
sides. Blank references contribute to coverage counts only.

Both aggregates are reported overall and by `group`. Optional manifest
fields `languages`, `scripts`, `type`, `direction`, `tier`, and
`multilingual` populate the `facets` in `summary.json` and the corresponding
rows in `summary.md`. A document contributes once to each of its distinct
language or script values, so those rows can overlap. Each facet only includes
documents with an explicit value for that field. The `multilingual` facet uses
the JSON object keys `true` and `false`.

Adapted for ReflowBench from the Vermicell EPUB converters fidelity benchmark.
See [NOTICE](../NOTICE).
