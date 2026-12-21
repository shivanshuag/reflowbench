# Publisher edition alignment

The offline pilot compares eight PLOS ONE JATS manuscripts and 22 ALCO TeX
sources with their catalog-pinned PDFs. The [pilot summary](edition-pilot.json)
records byte hashes, identity checks, sample counts, and review flags.
All 30 PDF and source hashes matched their pins. All 22 ALCO and seven PLOS
candidates met the distributed prose thresholds. The middle source band of
`plos-one-0315505` fell below the 50% threshold with 28 ordered, 44 ambiguous,
and 7 absent windows. The PDF metadata title for `plos-one-0321154` differed
under normalization. Its first-page title and source title agreed with the
catalog. Across all candidates the check found
11,078 ordered windows, 733 ambiguous windows, 384 absent windows, and one
unique window outside the ordered chain. Every candidate requires review
before its source can serve as ground truth.

## Repeat the check

Install the review extra and arrange the previously downloaded files by
candidate ID. Use `<id>.pdf`, `<id>.xml`, and `<id>.tex` in the three input
directories. The command checks both files against the catalog and existing
pilot manifests and needs no network access.

```sh
python -m reflowbench.edition --root . \
  --pdf-dir work/pdfs --xml-dir work/xml --tex-dir work/tex \
  --details-dir work/alignment-01 --summary work/alignment-01-summary.json
```

Keep the detailed output local. It contains sampled text, the JATS element
paths or TeX line positions, extraction gaps, and PDF locations. PDF page
numbers and normalized word positions are one-based. Cross-page hits record
the first and last pages.

## What the check measures

- PLOS identity uses the DOI shared by the catalog, publisher routes, JATS
  metadata, and first-page PDF citation. ALCO identity uses the catalog and
  publisher routes plus the DOI on the cover page. Both compare source titles
  with the catalog and check the PDF metadata and first-page text for the title.
- The extractor samples disjoint eight-word windows from uninterrupted source
  prose. It retains JATS prose around structural elements and records excluded
  article parts, unsupported elements, and structured obligations. For TeX it
  scans literal body text and a small allowlist of prose environments while
  skipping comments, math, command arguments, unrecognized environments, and
  the bibliography tail. It never executes TeX, loads external inputs, or
  expands macros. Short remainders and units without any sample are counted.
- An ordered hit must occur once in the PDF and once in eligible source prose.
  The check selects a maximum chain of nonoverlapping PDF windows in source
  order. Other unique hits are flagged as out of order, and repeated hits are
  flagged as ambiguous. The diagnostic retains pages without ordered matches
  and word gaps before, between, and after the ordered windows. Front matter,
  back matter, and skipped or unsampled content can all contribute to these gaps.
- Distributed evidence requires at least three ordered hits and at least half
  of samples ordered in each of five equal bands of source units. Ordered hits
  must also cover at least half of PDF pages and at least three pages when
  available. These pilot thresholds describe distribution. Local revisions,
  changes inside skipped structures, and different editions that share most
  prose can still pass. The chain uses text-layer extraction order and does not
  establish visual reading order.

## Legacy PLOS misses

The earlier [JATS pilot](source-draft.md) missed 115 sampled anchors. This check
reproduced all 115 misses. A position-sorted text extraction recovered 5.
Another 97 had a nearby text-layer variant with at least three quarters of the
anchor preserved as an exact prefix and suffix around a short token difference.
These variants can arise from text extraction or edition differences.
The other 13 remained unresolved in the text layer. Visual review is needed to
determine the cause of individual discrepancies.

For evidence beyond sampled prose see the [math evidence pilot](math-evidence.md),
[structure pilot](structure.md), and [bilingual story alignment](story-alignment.md).
