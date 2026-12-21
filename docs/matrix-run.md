# Reviewed selectable-text matrix

Run from the repository root after creating the frozen reviewed manifest and the
local tool ledgers.

```sh
python -m scripts.matrix_run \
  --manifest "$frozen_manifest" --freeze-sha256 "$expected_sha256" \
  --packs "$reviewed_packs" --pdfs "$reviewed_pdfs" --publisher "$publisher_files" \
  --runs "$run_root" --out "$new_summary_json"
```

Supply the expected manifest digest from the review freeze. The runner validates
the manifest bytes and checks each reconstructed reviewed bundle against its
manifest record. The PDF digest must match the tool's ledger entry and each
emitted EPUB must match the ledger's output digest. Native refusals bind their
report and log digests, including when the ledger records the converter's exit
status as refusal metadata. A generic refusal binds the marker's structured contents
to the ledger and verifies its digest when one is declared. Error and timeout
rows bind the PDF and absence of an EPUB through the ledger. Diagnostic logs are
hashed when present and compared with the ledger when it declares their hashes.
The report records digests of the full ledgers, which can contain extra IDs
outside the selected freeze. Every selected ID must appear exactly once per tool.

The native EPUB track covers Calibre and Vermicell. The extraction-only track
covers Poppler, PyMuPDF, pdfminer, pypdf, PDFium, PDFBox, PDF.js, and CAM::PDF.
Both tracks use the same source-defined selectable units and EPUB body-text
normalization. Table rows and display formulas routed by source evidence are
excluded from the selectable reference units. The separate editorial ordered CER
uses the full editorial target and measures whole-text order and completeness.
Ordered CER includes a distance to empty text for refusals, failures, and empty
outputs, with separate status counts for each. It uses exact Levenshtein distance
after collapsing whitespace. The bounded-document count is zero.

The selectable-text scores use the matching rules from
[Content alignment](content-alignment.md). Coverage measures reference units and
characters that could be matched. Matched CER and anchored inversions measure
matched content, given those coverage results. The pairwise intersection compares
only units matched by both tools on documents for which both emitted EPUBs.
Per-tool summaries show the full corpus, every document that tool emitted, and
the shared set of documents every tool in its track emitted. Each emitted EPUB with
empty normalized body text belongs to those emitted cohorts and has its own status.

The exact-duplicate and exclusion counters reserve expected occurrences and
protect matched retained content, including excluded phrases found inside that
content. Characters are counted once within each counter. Overlapping exact
exclusion spans are removed when they overlap a duplicate span. These diagnostics
use exact whole-span matches. Short labels such as page numbers can coincide
with unrelated text, so these counts alone cannot establish that the output
copied page furniture. Partial and transformed duplicates can escape the exact
counters.

The summary is suitable for sharing without the local source text, output text,
failure messages, or artifact paths. It reports text scores and provenance
digests for an unofficial benchmark. Neither track scores visual or semantic
preservation through these measurements.
