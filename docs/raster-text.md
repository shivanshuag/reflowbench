# Reviewed raster text in the HAL French guide

The supplemental review records which unresolved text units from *Les licences
dans HAL* are visible in images referenced by the two frozen EPUBs. It compares
the source page with the EPUB images at their original size and enlarged. A full
unit requires every part of its reference phrase to be distinguishable. A partial
unit has identifiable text and at least one portion that the reviewer could not
confirm from the pixels. The published record contains hashes, unit IDs and
review decisions. [Paired pilot record](raster-pilot.json)

| Frozen output | Reference units | Selectable matches | Alignment unresolved | Full raster review | Partial raster review |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibre | 27 | 19 | 8 | 3 | 5 |
| Vermicell | 27 | 13 | 14 | 9 | 5 |

Both EPUBs have fully visible publisher and licence marks and a visible diagram
heading. Vermicell also rasterizes two section headings and the four units in
the links and contact box. In both versions, the diagram's four explanatory
panels and footer have legible headings or labels, with some smaller text too
blurred to verify the entire unit. These five units receive partial evidence.

The reviewed image references have empty `alt` attributes. The raster counts
document model-reviewed visual presence only. Selectable alignment, exact
character fidelity, reading order, accessibility and link behavior retain their
existing measures.

From the repository root, use the frozen outputs, editorial pack and
[content alignment](content-alignment.md) artifact to verify the published counts.
Set `pdf` to the source PDF matching the review record's SHA-256.

```sh
id=hal-licenses-slides-fr
pack=work/first5/$id
pdf=work/review-02/candidates/pdfs/$id.pdf
python -m reflowbench.raster_text \
  --review docs/raster-pilot.json \
  --alignment "work/content05/$id/alignment.json" \
  --plan "$pack/plan.json" --reference "$pack/reference.txt" --pdf "$pdf" \
  --baseline "work/first5/calibre/$id.epub" \
  --candidate "work/first5/vermicell/$id.epub"
```

The verifier checks the frozen inputs, recomputes the alignment against its
stored text stream, and permits only unique unresolved unit IDs. Each image
must be a local raster referenced by an image element in the logical spine and
match its recorded hash. These checks bind the attestation to the artifacts.
Inspecting the pixels and deciding whether a unit is legible is a separate model review step.
