# Corpus registry

A corpus manifest contains one UTF-8 JSON object per line. Store each source
PDF and its independently prepared UTF-8 plain-text reference alongside or
below the manifest. Declare the PDF's lowercase SHA-256 digest in each row.
The validator checks the source digest and reads the reference as nonblank
UTF-8. A reference should preserve the intended reading order, including
text from tables or formulas when relevant.

The [corpus schema](../reflowbench/schemas/corpus.schema.json) describes row
fields. Each document has a stable ID, a document type, a tier, and a list
of features. Optional `group` values control comparison grouping and
default to the document type.

Record all languages present as BCP 47 tags and all scripts as ISO 15924
codes. Use `direction` to record the intended reading direction of the
document. Mark `multilingual` when the document contains more than one
primary language subtag. Tags that vary only by locale or script count as one
primary language for this purpose. Validation checks the shape of the tags.
The coverage summary counts documents per language, script, direction, type
and tier across the corpus and within the multilingual subset. A document
can contribute to multiple languages or scripts.

Record the publisher and a redistribution licence identifier. The validator
accepts Apache-2.0, BSD-2-Clause, BSD-3-Clause, CC0-1.0, CC-BY-3.0,
CC-BY-4.0, CC-BY-SA-3.0, CC-BY-SA-4.0, MIT, Unlicense and Public-Domain.
Use tier `synthetic` for original, generated fixtures. For externally
sourced material, include an HTTP(S) `provenance` URL documenting the source
and its rights. Confirm the declared redistribution terms apply to the exact
PDF and reference, including embedded fonts and artwork. Preserve any
required attribution and licence notices.

The optional inline [truth object](../reflowbench/schemas/truth.schema.json)
holds ordered annotations for headings, navigation labels, captions,
superscripts and subscripts. Expressions and passages are literal probes
in selectable body text. Tables are arrays of rows, with cells represented
as text strings. A `nested_tables` entry has `parent` (the outer table's
rows and cell text, excluding nested tables), zero-based `row` and `column`
indices for the containing cell, and `rows` (the inner table's ordered rows
and cells). Count physical cells in the markup without expanding row or
column spans. Use `math_superscripts` for ordered MathML superscript probes with separate
`base` and `exponent` text labels. Omit an annotation key when
it has no ground truth.
An empty array asserts that the corresponding annotation contains no items.

```sh
python -m reflowbench.registry validate corpus/manifest.jsonl
python -m reflowbench.registry pair corpus/manifest.jsonl before after --out reports/pairs.jsonl
```

Each run directory must contain exactly one outcome per corpus item,
either `<id>.epub` or an explicit `<id>.refusal.json` record. A refusal
record contains a nonblank `code` and an optional string `reason`. Missing
outputs, conflicting outcomes and malformed refusal records fail pairing.
A timed-out or failed conversion needs a complete rerun before pairing.

The output JSONL contains reference and emitted EPUB paths relative to
the pair manifest. A refused side is represented as `null` in `before`
or `after`, with the explicit refusal preserved in `before_refusal` or
`after_refusal`. The manifest also carries the corpus annotations used by
the comparison.
