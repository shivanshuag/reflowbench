# Paired EPUB controls

The [control report](reflow-controls.json) records observed and expected outcomes for 27 paired EPUBs. Each pair runs a valid rendering and a targeted mutation through the scoring code. The gate exits 1 if a valid rendering is rejected or a mutation fails to change the intended result. The synthetic pairs run without the private review inputs.

```sh
python -m reflowbench.reflow_controls
python -m reflowbench.reflow_controls --root work/recheck5 --out docs/reflow-controls.json
python -m unittest discover -s tests -p 'test_reflow_controls.py'
```

The controls cover licensed Unicode normalization and accent loss, genuine repeats and omissions or extra copies, note relocation and broken backlinks, flexible reading order and required precedence, heading demotion, figure and caption association, a resolvable callout pointing to the wrong figure, table cell order, inline math placement and equivalent formatting, and math damage from dropped operators or changed script roles. The local run adds corrected prose samples across all five sources, a complete relocated German note and a version with a lost clause, Arabic vowel loss in a bilingual passage, and PLOS inline math at a changed prose offset and in repeated or swapped table cells. The report includes only control names and outcomes.

The inline math scorer checks offsets against EPUB spine text and preserves script roles within the identified slot. Table alignment uses row and column spans together with a source ID, a local caption, or multiple distinctive unchanged cell values at corresponding coordinates. Dash variants can support table identity while a changed operator still fails the exact math check. Identical competing table matches and incompatible table shapes leave placement unassessed. Unmatched prose context also leaves placement unassessed. The scorer ignores whitespace and explicit line breaks for alignment, and leaves complex native math unassessed where supported glyph or exact tree comparisons cannot determine equivalence.

The objective JATS math pair shows a separate scoring limit. A dropped operator fails selectable text, while coverage and structure stay unassessed. The corrected-offset check independently detects the same operator loss on coverage and structure. The figure association and table cell controls also exercise the existing structural evaluator, and the callout test exercises the corrected comparison's relationship scorer. These automated outcomes cover linked, identifiable elements and text or markup comparisons. Visual correspondence and mathematical meaning outside the supported comparisons still require review.

Pass `--objective-math` to add the calibrated inline math pairs. The scorer uses a unique prose alignment or a sequence with one native MathML element per source equation to locate adjacent formulas. Competing textual cuts remain unassessed. The scorer uses exact paired prose phrases as a fallback across nearby sibling paragraphs and rejects duplicate or object-interrupted windows. An empty slot within an established window fails placement.

The calibrated comparison preserves fraction grouping, script attachment and mathematical alphabets. It accepts a bounded set of equivalent representations, including typographic minus signs, Unicode and XHTML scripts, and slash fractions with explicit grouping for compound operands. It can ground math cells in a table with reformatted divider rows or in row cards with agreeing row and column labels. Values whose positions or labels remain ambiguous stay unassessed.
