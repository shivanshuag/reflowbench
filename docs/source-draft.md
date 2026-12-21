# PLOS ONE source-backed body drafts

The draft builder pairs publisher JATS with a catalog-pinned PDF. It checks the
PDF and XML SHA-256 digests and compares the DOI in both catalog URLs, the
manuscript URL, the JATS article metadata, and the PDF's first-page PLOS ONE
citation. Matching DOIs establish article identity. A publisher can change the
text or markup at the same DOI, so edition alignment remains an editorial check.

Install the PDF reader with `python -m pip install -e '.[review]'`. Retrieve the
catalog PDF with `python -m reflowbench catalog fetch` and save the publisher
manuscript locally. Use the XML digest from the
[pilot manifest](source-draft-pilot.json) to rerun a pinned pilot draft, or record
the digest when acquiring a new source. For the example below, place the PDF
in `work/pdfs` and the manuscript in `work/xml`.

```sh
python -m reflowbench.source_draft corpus/catalog/papers.jsonl plos-one-0315505 \
  --pdf work/pdfs/plos-one-0315505.pdf \
  --xml work/xml/plos-one-0315505.xml \
  --source-url 'https://journals.plos.org/plosone/article/file?id=10.1371%2Fjournal.pone.0315505&type=manuscript' \
  --source-sha256 93cdcc31b13538197b1ab608fb4149c7a19e5f57a09a356d640fa90f9822856d \
  --out work/plos-one-0315505.draft.json
```

The JSON draft retains the main JATS body's section hierarchy, headings, and mixed
text and inline markup in source order. Each node has its structural path and any
publisher-supplied ID. Paragraphs link to separate inline and display math,
table, and figure obligations. Obligations carry source XML and available captions,
labels, and asset references, and nest where, for example, a table contains
formulas. An editor still needs to check mathematical notation, table structure,
figure assets, and PDF placement. External assets are listed by reference and are
outside this command's retrieval scope. Body tags outside the parser's supported
set carry an `unsupported-element` flag. Front matter, back matter, and
sub-articles are reported as excluded parts.

The diagnostic looks for short samples of uninterrupted prose in the PDF text
layer in source order. Missing and out-of-order samples are review cues because
edition differences, PDF extraction order, and glyph encoding can produce
similar symptoms. The diagnostic skips prose with fewer than eight uninterrupted
words and samples at most two anchors per prose node. Review the visible pages
to resolve cues and verify content outside those samples. Drafts stay
`unreviewed` and are outside benchmark scoring.
