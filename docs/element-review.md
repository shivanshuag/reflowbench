# Five-document element review

The review overlays independent element observations and decisions on the existing five-document layer and semantic freezes. [The public report](elements5.json) contains counts, node identifiers, and scope statuses. Source observations, decisions, and effective graphs live under `work/recheck5/`. Keep these working materials local.

The verifier rebuilds the existing layer freeze and compares it to the pinned baseline. It checks exact node coverage across the text, visual, and math observations, validates source coordinates and inline character spans, requires adjudication on all figures and equations, and applies scope decisions wherever the layer freeze had blocked a category. Table math spans use zero-based source row and cell indices and half-open offsets within the cell text. Prose math spans are half-open offsets in the referenced graph text. Normalized PDF bounds can overlap at adjacent glyphs or neighboring rows. Exact reuse of an equation bound and overlapping character spans in the same parent text or cell are rejected.

The effective graph contains the applied fields and local evidence for each node. Each changed node records the original field values and identifies added fields. Scoped decisions retain their limits, including the distinct roles recorded for HAL metadata. The report separately counts nonmath nodes with inherited whole-page bounds and identifies those that retain them. Content corroboration does not establish exact orthography, reading order, relations, or graph completeness.

Replay with the SHA-256 recorded independently when the review was sealed.

```sh
python -m reflowbench.element_review --lock-sha256 e5bb8fece788fd9feebd8ef0b37474da0e07f8495f3b7a7a214f2dfac6e8485f
```

Replay validates the lock, each locked input, and the public report hash before checking that the reconstructed output matches the lock. It reconstructs and replaces stale local effective graphs in `work/recheck5/effective/`. To issue an initial lock after the evidence and decisions are final, use `python -m reflowbench.element_review --seal` and retain the printed SHA-256 separately. The seal command requires that the lock path be unused.
