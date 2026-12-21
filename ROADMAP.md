# Roadmap

The initial release focuses on a reproducible paired comparison of
reflowable EPUBs and synthetic controls for common text and structure errors.
The corpus sizes below are targets, with publication contingent on review.

| Target | Work |
| --- | --- |
| 100 documents | Establish versioned releases with reproducible inputs, checked references, licence and privacy review, and representative document types, languages, scripts, directions, and multilingual cases. |
| 250 documents | Expand underrepresented strata. Add independently verified annotations for difficult reading orders, tables, equations, and multilingual pages. Pilot separate native EPUB and shared-writer protocols. |
| 500 documents | Extend page-image and scan coverage. Pilot OCR and model evaluation and visual checks for bidirectional text, layout, and rendering. Compare equation text with annotated mathematical structure and rendering. |
| 1,000 documents | Scale independently verified references and review sampling. Publish stable splits, per-track reproducibility materials, and coverage by corpus stratum. |

At each phase, record the source and licence for every distributed artefact,
review embedded materials, and exclude private content. Version corpus
manifests, record source checksums, and retain reproducible generation or
retrieval instructions. For annotations derived from page images, record
the page and region, transcription conventions, and review status. Require
a second reviewer to verify annotations directly against the page images
before promoting a case to a verified tier. Record disagreements and
resolutions for later audit.

Design visual and equation checks around explicit references and published
review criteria. Report selectable text, visual rendering, and equation
structure as separate signals. Verify coverage across languages, scripts,
and reading directions, including mixed-language and mixed-direction
content within a document. See the [methodology](METHODOLOGY.md) for the
three evaluation tracks.
