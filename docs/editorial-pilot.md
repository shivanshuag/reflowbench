# Local editorial pilot

The first eligible comparison is blocked. Six local real-document draft packs were inventoried and validated against their reference text, PDF and editorial plan digests. All six had blank approval records. The eligible reviewed inventory is empty. A tier label, matching digests or a populated approval claim cannot establish independent review of the PDF transcription, dispositions and intended order. The pilot emits only provisional diagnostics and has no official scoring or ranking mode.

Twelve real-document output slots were checked. Ten EPUBs were diagnosed independently against their draft plans, and two explicit refusals were recorded without text diagnoses. Of the 16 annotated numeric folio exclusions across readable outputs, 14 had no exact token match and two matched numbers also present in intended or unresolved source text. There were no standalone folio candidates among those 16. Four phrase groups had extra exact occurrences of intended text. Five outputs had ordering discrepancies among the exact, individually attributable draft regions. These counts describe agreement with local drafts. In particular, missing exact phrases can reflect formatting, changes in punctuation or transcription errors. The real-document report and its pack-level inventory are local.

## Synthetic checks

The ordinary clean EPUB matched seven intended regions, omitted the covered text and all boilerplate, and had no unexplained text. The damaged EPUB kept the visible reading and omitted an intended sentence. It included two running headers, two running footers, one covered reading and two standalone folio candidates. Repeated phrases could be identified in aggregate, but their individual source occurrences could not be assigned.

The collision control reused the running header wording as a meaningful body label. The clean and damaged EPUBs both left the header attribution ambiguous. Additional negative tests exercise numeric collisions, inline numeric hits, extra occurrences, reading order, refusal handling and an unsupported approval claim.

Two local converter outputs on the ordinary synthetic survey illustrate the difference between raw and editorial targets. The output that omitted the folios had 8 raw character edits and 119 editorial character edits. The output with perfect raw text agreement had 0 raw edits and 127 editorial edits. Both outputs kept the visible reading 14 and exposed the covered reading 99. The edit totals measure distance to two different synthetic text targets.

## Running the pilot

Run from the checkout with the review dependencies installed. Each output directory may contain an EPUB or an explicit refusal artifact for each draft ID. Choose a new local report directory.

```sh
PYTHONPATH=. python scripts/editorial_pilot.py \
  --drafts "$DRAFTS" --pdf-packs "$PDF_PACKS" \
  --outputs "$FIRST_OUTPUTS" "$SECOND_OUTPUTS" --out "$LOCAL_REPORT"
```

The exact-phrase pass uses NFC and whitespace normalization on extracted EPUB spine text. It checks order only for individually attributable intended spans. Punctuation-only exclusions are held for review, and numeric candidates require a standalone extracted line and no match in intended or unresolved source phrases. A standalone candidate still needs source review. Exact matching has limited coverage of split, edited, visually reordered, or CSS-positioned content and cannot assess whether text is visually obscured in a reading system. Visual obligations, structure and accessibility require separate review.
