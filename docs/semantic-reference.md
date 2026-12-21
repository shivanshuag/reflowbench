# Independent review of semantic references

The semantic reference records reading order and relationships such as heading hierarchy, captions, and notes against a pinned source PDF and editorial pack. Keep the working directory and its text-bearing artifacts local. The CLI reports counts and validation fields without printing the source or reviewers’ remarks.

## Prepare and seal independent artifacts

List the document IDs in a local `ids` file, one per line. Put the source PDFs under the PDF root as `ID.pdf`. Put each existing editorial pack under the pack root as `ID/plan.json`, `ID/reference.txt`, and, when available, `ID/evidence.json`.

The author uses the source and pack to write `author/ID.json`. The independent reviewer inventories the source PDF in `blind/ID.json` without seeing the author graph or converter output. Record the distinct people or agents responsible for the two roles when sealing. The identity flags record attestations made by the operator.

```sh
python -m reflowbench.semantic_reference seal \
  --root work/semantic5 --pdf-root work/review-02/candidates/pdfs \
  --packs-root work/pilot50/packs --author AUTHOR --blind-reviewer REVIEWER
```

The seal pins the input PDF, reference text, plan, optional evidence, and both independently prepared JSON artifacts by exact file bytes. Preserve `seal.json` and keep the working directory access-controlled during review. The CLI creates each manifest exclusively and checks all hashes on subsequent runs.

### Role briefs

- **Author.** Use the source PDF and pinned editorial pack. Keep the blind inventory and converter output out of this phase. Inspect every page and map the plan elements to graph nodes, including exclusions. Record ambiguous relationships as uncertainties. Use order edges for precedence the source requires and leave valid alternatives unordered. Record every legitimate note placement supported by the source and the reading context. Submit the author graph before adjudication.
- **Blind reviewer.** Use the source PDF and these format instructions. Keep the pack, author graph, and converter output out of this phase. Review every page for headings, reading order, lists, notes and markers, captions, tables, figures, and meaningful exclusions. Give each discovery a locator such as a region, a nearby heading, and an occurrence number when labels repeat. Link related observations across pages and record ambiguous precedence or placement explicitly. Submit the inventory before seeing the author graph.
- **Adjudicator.** After sealing, use the source PDF, pinned pack, author graph, and blind inventory. Compare discoveries against the source before signing off. Record mappings and give reasons for rejections, final graph changes, and confirmations of unmapped nodes. Defer any point the source evidence cannot settle and record the affected scope. Verify the completed freeze before making it available for scoring.

The role identities attest who supplied the artifacts. The digests attest which bytes were sealed. Neither establishes what someone accessed before sealing. Run the blind phase in a separate workspace or session with access limited to its permitted materials. Keep source excerpts, reviewer notes, and graph text in the controlled workspace. Use concise local locators and share only approved summaries and pins.

If the source, pack, author graph, or blind inventory needs revision after sealing, record the reason and changed pins in a new review revision. Preserve the earlier seal and freeze. Repeat independent discovery for affected material before issuing the new seal if the revision changes what the blind reviewer had available.

### Graph and inventory formats

An author or final graph has `version` set to 1, the document `id`, `pdf_sha256`, `reference_sha256`, `language` as a BCP 47 tag, PDF page count as `pages`, `nodes`, `order`, and `uncertainties`. Order is a list of directed `[before, after]` edges. Uncertainties are a list of nonempty strings.

Every node has an `id`, `kind`, one-based `page`, normalized `bbox` in `[x0, y0, x1, y1]` order, `text`, and `source_ids` listing the editorial plan elements it represents. The graph must account for every plan element. Nodes can carry a language tag or `direction` of `ltr`, `rtl`, or `auto`. A graph can also set a direction.

- A heading adds `level`, `parent` as a heading ID or JSON null, and Boolean `toc`.
- A note adds `label`, `marker` as a noteref ID, and one or more `placements` from `inline`, `after-paragraph`, `section-end`, and `book-end`.
- A noteref uses `text` for the marker, `anchor` for the content node, and `target` for the note. The note and noteref must point to each other. An optional `offset` is a zero-based Unicode code point position in the anchor text. The end-of-text position is allowed.
- An exclusion uses kind `exclude` and adds a `reason`.
- Other nodes may use `anchor` for a related content node and `captions` for a list of caption node IDs.
- A continuation uses `continuation_of` for the preceding node and `join_with` for the string to insert between the text fragments. The string may be empty and the chain must be acyclic.
- A translation uses `translation_of` for the original node of the same kind or JSON null for an original without a translation target. A non-null reference must point across language tags and translation links must be acyclic.
- Where present, `section` is a heading node ID or JSON null for material without an assigned section.

These checks validate graph structure and references. The adjudicator verifies that a marker is placed at the intended offset, a join reconstructs the text, a translation corresponds to the original, and a node belongs to its assigned section. The gate does not validate inline math offsets, external link destinations, or relationships encoded in other extension fields.

The inventory contains `version`, `id`, `pdf_sha256`, `reviewer` set to `blind`, `pages`, `items`, and `uncertainties`. Each page entry contains a one-based `page` and a nonempty `observations` list. Each item has a locally unique `id`, a `kind`, a one-based `page`, and a `label`.

## Adjudicate and freeze

After sealing, a third person or agent compares the two artifacts against the source. Put the resulting graph in `final/ID.json` and the decisions in `decisions/ID.json`. This synthetic example shows the decision structure.

```json
{
  "version": 1,
  "id": "example",
  "adjudicator": "THIRD-REVIEWER",
  "seal_sha256": "<SHA-256 of seal.json>",
  "final_sha256": "<SHA-256 of final/example.json>",
  "items": {
    "inventory-heading": {"status": "accepted", "nodes": ["heading-1"]}
  },
  "author_only": {
    "paragraph-1": {"status": "confirmed", "reason": "Verified against the source page."}
  },
  "changes": {
    "node:heading-1": {"reason": "The source uses a higher heading level."}
  },
  "uncertainties": {
    "blind:0": {"status": "resolved", "reason": "Verified the heading hierarchy on the source page."}
  }
}
```

Each inventory item must map to one or more existing final nodes, including at least one on its page, or be explicitly `rejected` or `deferred` with a reason. An accepted mapping to an exclusion requires an exclusion-related inventory kind or a rationale. Every unmapped final node needs its own `confirmed` or `deferred` decision and reason. Justify each added, removed, or modified node under `node:ID` and each changed graph field (for example, `order`) under its field name. Disposition every indexed uncertainty in each artifact using `author:N`, `blind:N`, or `final:N`, with zero-based indices.

For example, the blind reviewer might record an overlooked marker at the end of the second paragraph under a heading on page 4, with its matching footnote below the rule. The adjudicator checks both locations in the PDF, adds the marker and note if confirmed, and maps the inventory discovery to both final nodes. Record the anchor, any supported offset and placements, the reciprocal binding, and reasons for the two additions. If the PDF shows the marker but its target cannot be established, record the affected item and uncertainty as deferred with the source evidence checked.

Run the same CLI with `freeze` and the three directory arguments. This writes `freeze.json`, which pins the seal, final graphs, and adjudications, and records counts of deferred reviewer items, final nodes, and uncertainties per document. A document with any deferred scope has `resolved: false`. Run `verify` with the same directory arguments to recheck the freeze against current inputs, or call `verify_frozen(root, pdf_root, packs_root)` from Python.
