# Content evidence

The frozen comparison verifies the evidence and verification digests before
passing the parsed evidence to `evidence_axes`. Routing uses reviewed editorial
target IDs. Display equations use `reference_span` and tables with structured
rows use the editorial row anchors nested under their JATS path. A table or
`table-wrap` obligation can also list explicit `row_span_ids`. Each ID must
identify a unique `table row` editorial anchor in the target order and can be
claimed by only one explicit table annotation. Table captions remain in
ordinary text. The same target IDs are routed for both converters, including refusals. Inline mathematics
remains in ordinary text. A free-form source obligation does not establish a
text exclusion. An `expected_rows` field can inform reviewed object fidelity.
It supplies neither span IDs nor structured DOM comparison data.

The display math axes count coverage, visual fidelity, meaning, structure and
selectable text separately. The adapter checks the result against the EPUB and
JATS digests, display inventory and review pins. The calling comparison also
checks the result artifact digest. In the PLOS pilot the 18 reviewed equation
images pass visual fidelity, meaning and structure and fail selectable text.
These counts describe different properties of the same displays. The existing
pilot math review covers only the PLOS JATS source.

Native tables are associated by exact source ID or publisher table DOI in an
object container. The adapter checks the ordered rows and cells, header roles,
explicit target scopes, and spans. Cell text comparison preserves signs and
superscript and subscript notation. This is a bounded DOM check. It does not
infer relationships in cards or images, verify visual appearance, or emulate a
screen reader. In the PLOS candidate three source-bound native tables have
differences in ordered rows, cell roles or spans, and two source-bound nonnative
tables have unresolved cell values and relationships. A failed exact cell
comparison reports a shape or notation mismatch and does not quantify how much
cell content is missing.

Visual obligations count separately. A bound packaged image can establish asset
presence. Visual fidelity and accessible equivalence remain unresolved without
output review. Refusals retain the source obligation counts with unresolved
axes. Missing evidence yields zero obligations. The aggregate contains counts
and routing IDs, with no text excerpts or local paths.
