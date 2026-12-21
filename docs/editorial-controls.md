# Synthetic editorial controls

The two-page survey log contains recurring headers and footers, changing folios, and body measurements and identifiers. On page two, a white rectangle covers an extractable reading and a visible correction is painted over it. The generator writes the raw text in PDF paint order and a v1 editorial plan that excludes the page furniture and covered reading. The plan binds to the PDF by SHA-256 and anchors each occurrence to a one-based page and a normalized bounding box measured from the top-left corner. The two readings share a baseline on page two, where the correction overlaps the covered text.

```bash
python -m pip install '.[review]'
python -m reflowbench.editorial_controls --out controls
args=(--pdf controls/source.pdf --reference controls/reference.txt --annotations controls/annotations.json
      --baseline controls/clean.epub --gate)
reflowbench editorial "${args[@]}" --candidate controls/clean.epub --out approved-report
reflowbench editorial "${args[@]}" --candidate controls/damaged.epub --out damaged-report
```

The approved run exits 0. The damaged EPUB carries the raw page furniture and covered reading into its body and drops “Keep the sluice closed.” Raw character edits drop from 127 to 24, while editorial character edits rise from 0 to 120. The gate exits 2.

To exercise repeated text across distinct roles, generate the collision variant. The meaningful body label exactly matches both excluded running headers. A single occurrence in the clean EPUB still leaves its source role ambiguous, so the gate exits 3 for review.

```bash
python -m reflowbench.editorial_controls --out collision --collision
reflowbench editorial --pdf collision/source.pdf --reference collision/reference.txt --annotations collision/annotations.json \
  --baseline collision/clean.epub --candidate collision/clean.epub --out collision-report --gate
```

The generator supplies authored controls for exercising the gate and produces `source.pdf` for inspection. These fixtures measure the gate against deliberately constructed EPUBs.
