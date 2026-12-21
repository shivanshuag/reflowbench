# Five-document semantic pilot

This exploratory comparison uses independently authored and model-reviewed
source graphs for five documents from the [50-document pilot](pilot50.md).
The source-only review records anchored structure, editorial interpretation,
and admissible note placements. The freeze binds the source graphs, the
blind inventory, and adjudication. Rejected items, deferred items, unresolved
uncertainties, and edits from the authored graph are tracked separately.

The pilot uses the existing Calibre and Vermicell native EPUBs and the
PyMuPDF extraction with a shared EPUB writer. It checks the PDF, transcription,
plan, evidence, and local converter artifacts against the
[50-document matrix](matrix50.json) before scoring. A refusal is recorded
separately and contributes no semantic scores. A deferred adjudication
withholds the document from pooled results. The `--exploratory` flag includes
provisional per-document metrics for deferred references. The common-scored totals use only
documents scored for all three tools. Rates pool the reported counts.

## Results

The review accepted 263 blind-inventory items and confirmed 354 final
nodes that were unmapped by the blind inventory. Adjudication recorded
43 changes from the author graph, resolved eight uncertainties, and deferred
four on the PLOS article. No inventory item was rejected or deferred.

Calibre and PyMuPDF with the shared writer returned all five EPUBs. Vermicell
returned four and refused the Arabic–English storybook. The PLOS article is
provisional, leaving four scored documents each for Calibre and PyMuPDF and
three for Vermicell. Counts below use the three documents scored for every tool.
The [full results](semantic5.json) include per-document and pooled metrics.

| Tool | Heading labels matched / expected | TOC label and target pairs matched / expected | Comparable / eligible main-order edges |
| --- | ---: | ---: | ---: |
| Calibre | 0/21 | 0/21 | 48/101 |
| Vermicell | 5/21 | 5/21 | 54/101 |
| PyMuPDF + shared writer | 0/21 | 0/21 | 80/101 |

Every comparable edge in this three-document subset was in the reviewed order.
Vermicell emitted 33 headings and 34 TOC entries, so its label precision was
5/33 and its TOC pair precision was 5/34. PyMuPDF's shared writer emitted
three TOC entries and the scorer matched none to expected pairs.

On the provisional PLOS article, Vermicell matched eight of nine TOC label
and target pairs and the single reviewed note body. It matched zero of one
reviewed note round trips. Calibre and PyMuPDF matched zero of nine TOC pairs
and zero of one candidate note body. The four deferred uncertainties keep
all three PLOS evaluations out of the pooled scores.

## German guide

The earlier matrix reported the following ordered character error rates against
32,164 reference characters. The semantic evaluation examines the linked note
body, the marker in its prose context, the return link, and whether the note
body appears in an admissible position. Those questions involve relationships
and editorial placement that the edit count cannot resolve.

| Tool | Ordered CER | Exact selectable note bodies | Anchored note markers | Exact typed or linked note bodies | Internally valid typed round trips |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibre | 0.22% (70/32,164) | 8/8 | 0/8 | 0/8 | — |
| Vermicell | 9.16% (2,947/32,164) | 0/8 | 5/8 | 0/8 | 7/7 |
| PyMuPDF + shared writer | 0.08% (27/32,164) | 8/8 | 0/8 | 0/8 | — |

All eight note bodies occur verbatim after normalization in the flattened
Calibre and PyMuPDF spine text. Both lacked typed or linked note candidates.
Vermicell moved seven notes from page footers into a shared back-of-book note
section. All seven typed links go to their note and return to their own
marker. Five match the reviewed marker label and prose offset. The scorer
could not uniquely anchor the reviewed prose for the other two.

After-paragraph, section-end, and book-end are all admissible placements in
this reference. The scorer requires an exact candidate note body and valid
forward link before checking placement. All seven relocated note bodies drop
the same 21 normalized characters at the end of the lead before the clause
list. The eighth note, on PDF page 9, stays in the chapter as ordinary text
with the same omission. These text and linkage defects leave zero
reference-qualified placements even though relocation to book-end is
allowed. [Vermicell finding VM-036](vermicell-findings.md#50-pdf-pilot-additions)

## Reproduce

With the local frozen semantic workspace, editorial packs, PDFs, and matrix
run directories present, use the recorded semantic freeze SHA-256.
The output path must be new.

```sh
python -m scripts.semantic_pilot --exploratory --runs work/pilot50 \
  --freeze-sha256 ddde5e2ccb31f78025de876a7b5e5934717669ce3bd0aad3e172e99fda0f02b4 \
  --out semantic5-rerun.json
```

The defaults are `work/semantic5` for the frozen workspace,
`work/review-02/candidates/pdfs` for the PDFs, and `work/pilot50/packs`
for the packs. `--runs` points to the parent of the converter directories
`calibre`, `vermicell`, and `pymupdf`. The local input artifacts are required
to reproduce the scores.

The five-source sample and model review limit the comparison to these
outputs and this editorial profile.
Source-anchored text matching can fail when text is altered, repeated, or
divided across structures. Reading-order accuracy is conditional on uniquely
matched, eligible endpoints and must be read alongside comparable-edge coverage.
