# Raster and selectable text in the original 25

The [review record](raster25.json) binds the original pilot's PDF, editorial plan, reference, later frozen alignment and native output or refusal by SHA-256. Each visual attestation identifies the plan unit and a packaged raster by EPUB member and SHA-256. Part of this audit is automatic across the whole cohort. Visual judgments cover the recorded units in two documents.

| Count across the original 25 | Calibre | Vermicell |
| --- | ---: | ---: |
| Returned EPUBs | 25 | 18 |
| Refusals | 0 | 7 |
| Units in refused documents | 0 | 218 |
| Selectable alignment matches | 666 | 776 |
| Alignment unresolved | 442 | 114 |
| Unassigned exact selectable witnesses | 50 | 8 |
| Reviewed full raster witnesses | 3 | 12 |
| Full raster witnesses with no exact selectable occurrence | 2 | 12 |
| Reviewed partial raster witnesses | 5 | 5 |
| Reviewed absent | 0 | 0 |
| Still unresolved after witness checks | 385 | 89 |

An unassigned exact witness is a whole phrase occurrence in the normalized selectable stream. The record supplies half-open character offsets. Repeated phrases can share a witness, and a full raster witness can overlap an exact selectable witness. The counts measure evidence for individual units without asserting one-to-one placement or correct reading order. A full raster witness with no exact selectable occurrence establishes legibility in pixels and the lack of an exact live-text witness. Selectable fragments or altered spellings can still survive. A partial raster witness establishes that some of the reference unit can be identified in pixels.

An absence decision requires a positive source-region check, a review of the complete selectable stream, all spine chapters, and all rendered media including the cover. The verifier requires explicit scope and a matching chapter and raster inventory. It rejects the decision if the exact phrase occurs or if every reference token occurs somewhere in the stream. These checks bind a review to the input and guard against weak claims. A reviewer still has to establish absence by examining the rendered content. No recorded text unit cleared that bar. Refusals carry their own artifact hashes and contribute no absence decisions.

## Reviewed cases

- **`hal-licenses-slides-fr`**. The prior pixel attestations bind to the same native EPUBs and unresolved unit IDs in the new freeze. Calibre's `p001-r001` also has an exact selectable occurrence, leaving two full raster units without an exact selectable occurrence. Vermicell has nine such units. Each version has five partial witnesses in the diagram and footer. The older first-five alignment file fails recomputation with the current aligner. The original attestation hashes are preserved, and this review checks the later frozen alignments against the native output.
- **`civic-qld-banana`**. Source-region and EPUB image comparisons confirm three full witnesses in Vermicell body crops at `p001-r015`, `p001-r016` and `p001-r037`. Each has an empty image alternative and lacks an exact selectable occurrence. The three unresolved case headings do have exact selectable witnesses in multiple places. Calibre has six unresolved units with exact occurrences, including repeated graph commentary. That repetition limits attribution to any individual case.
- **`global-w4289308559`, Calibre**. The aligner assigns 6 of 34 units. The selectable stream shares 2,386 of the 2,467 required tokens with multiplicity. Three unresolved IDs have exact whole-phrase witnesses. In `p01-12` and `p01-13`, source sequences survive in interrupted runs separated by marginal information or split words. In `p02-21` and `p02-22`, prose from different columns is interleaved. The low assignment rate reflects difficulty recovering contiguous passages from damaged reading order.
- **`agrmet-2400026`, Calibre**. The aligner assigns 22 of 99 text units. Of the 4,507 tokens in those units, 4,147 occur in the selectable stream with multiplicity. The inventory here covers alignment units after the semantic exclusions. `p01-2` has nine exact selectable occurrences. `p01-12`, `p01-15`, `p02-23` and `p02-24` survive in runs interleaved with neighboring material. The object review also identifies conversion damage to numbered formula structure and notation. That damage and the cross-column order persist even where individual prose fragments survive. [Object fidelity](object-fidelity.md)

Token overlap disregards order and may count words that recur elsewhere. The two outlier inspections establish recoverable fragments and conversion-induced interleaving. The remaining unmatched units retain their unresolved status, and the published selectable alignment metrics keep their original interpretation.

Run the verifier from the repository root with the original pilot directory, native alignment root, editorial packs and candidate PDF directory.

```sh
python -m reflowbench.raster_cohort --record docs/raster25.json \
  --alignment-dir "$alignment_dir" --packs "$packs" --pdfs "$pdfs" --pilot "$pilot"
```

The verifier checks the cohort IDs, input hashes, plan units, refusal declarations, EPUB text streams, stored alignments, witness locators and published counts. Visual legibility remains a review judgment.
