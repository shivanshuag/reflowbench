# Pinned JATS mathematical evidence

The [source draft pilot](source-draft-pilot.json) pins eight PLOS ONE JATS manuscripts and lists their body obligations. The math inventory validates each manuscript's SHA-256 and DOI, and checks the full obligation counts and count of nested mathematical obligations against the pilot. It uses the same source paths as the [source draft](source-draft.md), so a reviewer can join on candidate ID and `source.path`. Each formula records its inline or display role and the enclosing obligation chain from outer to inner, including tables, figures, and formula groups where present. The inventory covers the article body.

```sh
python -m reflowbench.math_evidence docs/source-draft-pilot.json \
  work/source-01/xml work/alignment-01/math \
  --summary docs/math-evidence-pilot.json
```

The local JSON contains formula XML, ordered source representations, graphic references, and a tree for each MathML representation. The tree keeps expanded element and attribute names, attribute values, text, and child order, including scripts, limits, fraction operands, and grid cells. XML parser normalization applies. The digest identifies the parsed tree and is sensitive to whitespace in text and tails. A MathML `mtable` is counted as a layout grid. Its row cell counts summarize the direct `mtr` and `mtd` structure. Identifying a grid as a matrix requires review.

One formula obligation can have multiple representations. The inventory flags these alternatives, graphics without MathML, absent MathML, unsupported formula markup, and missing graphic references. Reference collection records source links without opening the images. The [pilot summary](math-evidence-pilot.json) contains counts only. It counts 2,661 formula obligations, including 594 nested inside other obligations. Each has a MathML representation and an alternate graphic reference.

Markup comparisons detect structural changes such as reordered script arguments, transposed grids, and edited cells. Semantic equivalence and fidelity to the printed edition remain reviewer decisions. Each record requires review, and the summary keeps every article unreviewed. See the [edition review workflow](edition.md) and [structural evidence workflow](structure.md).
