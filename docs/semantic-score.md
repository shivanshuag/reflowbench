# Semantic EPUB scoring

The scorer reads the EPUB 3 XHTML spine and the EPUB navigation document and compares them with the frozen, independently reviewed graph. It reports separate dimensions alongside existing text fidelity metrics. It produces aggregate counts and rates without source text, EPUB excerpts, or paths.

```bash
python -m reflowbench.semantic_score \
  --root /path/to/private/semantic-reference \
  --pdf-root /path/to/pdfs --packs-root /path/to/packs \
  --id DOCUMENT_ID --epub /path/to/conversion.epub
```

Use `--status refused`, `--status missing`, or `--status failed` in place of `--epub` when the conversion produced no output. A malformed or unreadable file has its own status. Deferred adjudication blocks verified scoring. The optional `--exploratory` flag returns diagnostics labeled exploratory with deferred counts. Exclude those scores from verified totals. The Python API is `score_epub(epub_path, graph, reference_state=state)`, where callers pass a validated graph and its freeze manifest document record.

## Dimensions

- **Notes** report exact normalized body text, a linked marker in the expected source anchor, a working forward route to the expected body, the full forward and return path, placement among those allowed by the graph, and completion of all relations. Placement and return-path credit are independent once the forward route resolves. A body can earn `body_text` credit independently of the route when a semantic declaration or a link exposes it. The separate `selectable_text` witness counts exact, whitespace-normalized note phrases anywhere in the visible spine, including lists and flattened prose, with each occurrence consumed at most once. An adjacent reviewed numeric label can establish the phrase boundary. This witness measures text survival and gives no semantic credit. Typography, whitespace and Unicode composition receive limited normalization, and the scorer accepts a conventional leading note label and excludes return controls from the body. The raw internally working typed round-trip rate uses output marker count as its denominator and awards zero reference credit. Missing or changed body text can prevent reference-qualified forward and return credit even when users can follow both links. Interpret route integrity from the raw typed diagnostic and content preservation from the reference-qualified counts.
- **Headings** report label precision and recall, exact label plus HTML level precision and recall, hierarchy, and accuracy on comparable reviewed precedence pairs. Levels and hierarchy come from native XHTML headings. Identity-sensitive metrics require a unique normalized label in the source and output.
- **TOC** reports label, resolved heading target, and paired label-target precision and recall, plus hierarchy and accuracy on comparable reviewed precedence pairs. A file or wrapper target can resolve to a heading when that heading begins its content. Nested TOC lists establish the output hierarchy, and graph parents establish the reference hierarchy after projecting to headings expected in the TOC.
- **Main order** reports supported, comparable, and matching reviewed edges among long exact text spans. A span needs six words or at least twelve characters from scripts commonly written without word separators. The scorer excludes note bodies and their markers from main order and requires exact, unique, nonoverlapping anchors before comparing an edge. Report the coverage alongside accuracy.

A nearby prose marker and a connected body may sit inline, immediately after the paragraph, at the end of the local heading-delimited prose segment, or after all main prose. The placement category can overlap when one location satisfies more than one condition. The scorer checks that the marker sits within the anchored span or at the edge of an exact paragraph anchor. When the graph supplies a marker offset, the link must appear at that codepoint in the anchor text, allowing normalized whitespace at the boundary. A whole-paragraph anchor without an offset allows the link to appear anywhere in the anchored text. A bare number, including a superscript, earns zero linked-marker credit.

## Interpreting results

This is an EPUB DOM measurement. CSS, visual layout, pop-up behavior, NCX-only navigation, external targets, image-rendered text, tables, and math relations are outside its scope. An unresolved identity, tokenization or transcription difference, unsupported navigation convention, or ambiguous duplicate can lower coverage and reference credit. Rates with an empty denominator are null. Heading and TOC order use transitive reachability in the reviewed order graph. Report comparable pairs and eligible pairs alongside order accuracy. Unconstrained branches can appear in either order. These diagnostics do not alter the legacy score.

The synthetic controls use the same reference for ordinary linked inline, after-paragraph, section-end, and book-end variants. They also alter the linked note content and route, break backlinks, remove markers and bodies, change a marker's anchor, and damage heading levels, hierarchy, labels, and navigation destinations. Use these controls to check calibration and present document-level numerators and denominators. The German guide is the primary note-placement case. Treat results across the remaining pilot documents as scope and coverage evidence and keep exploratory diagnostics separate from resolved references.

The [five-document placement review](placement5.md) adds optional, source-bound alternatives and checks for missing content and incorrect order.
