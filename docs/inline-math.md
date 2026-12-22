# Inline mathematics in the EPUB spine

Run the diagnostic on one JATS article and an EPUB derived from the same article.

```sh
reflowbench inline-math ARTICLE.xml ARTICLE.epub
```

For a [source-draft manifest](source-draft-pilot.json), name each XML and EPUB file after its candidate ID.

```sh
reflowbench inline-math --pilot PILOT.json --jats-dir XML_DIR --epub-dir EPUB_DIR
```

The diagnostic checks selectable XHTML text in the linear spine. It requires two
exact prose anchors from the same JATS paragraph, each with at least two words
of at least two letters. It uses up to seven words on each side and requires
each anchor to occur once in the EPUB spine. The anchors must bound a short gap
in the same XHTML text block. It excludes duplicated source anchor pairs, image
and native MathML gaps, and formulas outside supported body prose. Image
alternative text provides no evidence of selectable math.

The comparison preserves case, Greek letters, signs and mathematical
alphabets. It reads HTML subscript and superscript markup and common Unicode
script characters, including transpose markers, in sequence relative to their
bases. It recognizes MathML fractions with a single alphanumeric glyph in each
operand and accepts their slash or vulgar-fraction representation in EPUB
text. It compares canonical Unicode, ignoring formula whitespace and allowing
hyphen-minus for minus. MathML variants with Unicode counterparts remain
distinct from plain letters. Complex fractions, accents, matrices and scripts
with multi-glyph or nested bases are outside the supported source subset.

Results report the original formula ID and ordinal, the prose anchors when
available, the EPUB spine member when localized, and the expected and observed
glyph sequences when comparison is possible. A difference identifies a region
for inspection. It may reflect a PDF/JATS discrepancy, text extraction or layout
damage, or a typographic substitution. This DOM comparison does not interpret
CSS styling, generated content, or page layout. Script attachment is inferred
from the sequence and the explicit markup or Unicode characters.

| Status | Meaning |
| --- | --- |
| `match`, `difference` | The bounded XHTML text was compared. |
| `outside_prose` | The source formula lacks a supported paragraph context. |
| `unsupported_source_math` | The source formula lacks a comparable MathML representation. |
| `insufficient_prose` | At least one source anchor lacks sufficient prose. |
| `ambiguous_source_anchors` | The same anchor pair surrounds multiple source formulas. |
| `anchors_not_found`, `ambiguous_anchors` | At least one EPUB anchor is absent or nonunique. |
| `anchors_out_of_range` | The EPUB anchors fail the block, order, or gap-length check. |
| `opaque_epub_gap` | The region contains unsupported content such as an image or native MathML. |

The [offline pilot](inline-pilot.json) records counts, artifact hashes and
tool versions for eight PLOS articles. The eligible denominator includes source
formulas with supported MathML and usable, nonduplicated anchors. Coverage
counts how many eligible formulas could be compared. An unresolved eligible
formula contributes to coverage accounting. This diagnostic and its pilot
remain outside official benchmark scores and rankings.

## Experimental equivalence check

For a slot already located in the EPUB, this opt-in Python helper accepts
the usual sequence of `(character, script_roles)` tokens and the source
formula's MathML.

```python
from reflowbench.placement_math import matches_experimental_notation, notation_key

source = {"mathml": source_mathml}
items = notation_key(source_mathml)
recognized = matches_experimental_notation(
    tokens, source, named_numerator=(3, "Deviance")
)
```

The annotation identifies a zero-based index in `items`. For this example,
the caller has verified that the numerator of the fraction at index 3 in
`MI=(Deviance)/(2N)` names a single quantity. The helper can then recognize
`MI=Deviance/(2N)`. For the source call `H(CEP|SEP)`, pass
`conditional_bar_at=5` after verifying that the vertical bar is a
conditional operator. This recognizes `H(CEP∣SEP)`. A false result means
the experimental equivalence did not apply. Benchmark scorers do not call
this helper.

The [reviewed replay](reading-audit.md#when-different-notation-is-valid)
runs this helper separately on three archived EPUBs. Preserve spaces inside
the located expression when passing tokens. They distinguish a named quantity
from several separate identifiers. The [role manifest](inline-math-roles.json)
binds the annotation to the document, the source and reference hashes, the
formula ID and its exact MathML hash.
