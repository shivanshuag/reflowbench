# Frozen object and cross-reference checks

The [five-document results](layer-objects5.json) report Calibre, Vermicell, and PyMuPDF outputs identified by the [50-document matrix](matrix50.json). Each document keeps verified scopes and provisional diagnostics apart. A blocked layer category remains provisional. A document with semantic deferrals also remains provisional for these checks because the semantic freeze exposes aggregate deferral counts.

Each dimension reports the numbers of passes, failures, unassessed obligations, and inapplicable obligations. The dimension denominator counts passes and failures. The category obligation count includes unassessed records. Missing evidence therefore reduces assessment coverage even when it leaves the assessed fraction unchanged.

## Objects

- Table rows and figure rows come from the final overlay's graph nodes. Previously reviewed obligations map through an exact content or source ID, matching object kind and page. Only unique mappings transfer ratings.
- The [previous object review](five-objects.json) contributes ratings only when the source PDF, original evidence pack, review, and EPUB hashes agree. Visual judgments require rendered review evidence. Native table markup, table accessibility, figure equivalents, association, and coverage retain independent counts.
- The [previous math review](five-math.json) supplies pinned judgments for the two reviewed PLOS EPUBs. The JATS inventory maps formulas by element identity and role. The objective matcher also examines PyMuPDF against the same JATS input. Coverage, visual fidelity, meaning, equation structure, selectable notation, and detected native math retain independent counts. Unreviewed visual outcomes stay unassessed, and heterogeneous or unresolved representations leave native math unassessed.

## Cross-references

Every frozen relation whose kind ends in `-callout` contributes an obligation. The check locates the label in its source paragraph or marker anchor, resolves local hrefs against visible spine destinations, and corroborates the target using its local text, caption, or accessible equivalent. Destination IDs resolve links but do not corroborate content. Multiple relations sharing one source and label require distinct anchors. A swapped link can pass integrity while failing target semantics, while an extant destination without distinguishing text can pass integrity and leave semantics unassessed.

The current structural matcher is deliberately bounded to recognizable textual anchors and destination evidence. Edition changes, linked citation ranges without individually linked labels, and rasterized objects can reduce the number of assessable relations. The check does not inspect layout or infer readable text from image pixels.

In the German guide, the layer check corroborates one of nine callout obligations in Vermicell, whose matched source and label have an intact href. Its destination remains unresolved under the exact local-text check. The other eight lack a qualifying source-and-label match for this check, so their href integrity is unassessed. The earlier note-specific semantic check uses marker offsets and note candidates across eight notes. It reports five anchored markers and seven valid typed round trips, and records the missing text in the relocated note bodies. These checks use different obligation sets and matching criteria. [Semantic findings for the German guide](semantic-pilot.md#german-guide)

## Reproduction

Run from the repository root with the frozen local inputs and a new output path. Use the independently pinned freeze digest from the results.

```sh
python -m reflowbench.layer_objects \
  --freeze-sha256 "$(jq -r .freeze_sha256 docs/layer-objects5.json)" \
  --out layer-objects5-rerun.json
python -m unittest discover -s tests -p test_layer_objects.py
```

The CLI calls the six-layer freeze validator before opening matrix outputs. The result includes artifact and evidence digests, statuses, and counts.
