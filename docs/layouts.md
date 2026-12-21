# Synthetic layout fixtures

Generate three single-page original PDFs with selectable text, UTF-8
references, and reference and mutated EPUB 3 controls. The generator uses
Typst's bundled fonts.

```sh
python -m pip install '.[fixtures]'
python -m reflowbench.layouts --out build/layouts
python -m reflowbench.registry validate build/layouts/manifest.jsonl
python -m reflowbench.registry pair build/layouts/manifest.jsonl build/layouts/reference-epubs build/layouts/mutated-epubs --out build/layouts/pairs.jsonl
python -m reflowbench.compare build/layouts/pairs.jsonl --out build/layouts/results
```

| Fixture | PDF layout | Mutation |
| --- | --- | --- |
| `wide-table` | A 13-column table spans about 782 of 842 points on landscape A4. It has one header row and eight data rows. | Drops the June column and its eight values. |
| `figure-gallery` | Eight captioned vector bar charts occupy a two-column, four-row gallery. | Drops the fourth chart and its caption. |
| `independent-articles` | Two independent articles have equal prominence. Each has two paragraphs and the articles share a document title. | Alternates paragraphs between articles, interrupting both articles. |

For `independent-articles`, either complete article may come first. The
optional truth field `alternate_reading_orders` accepts arrays that permute
all canonical `passages`. Each canonical passage must occur exactly once in
the primary text reference and follow the order declared there. The scorer
reorders those literal spans in the existing reference and retains the text
outside them. Each output is evaluated against the approved order yielding
the lowest normalized character error rate, with ordered passage coverage
used to break ties. Character and passage results use the same winning order.

The figure control measures caption content, caption order, and figure
element counts. The character comparison does not assess the appearance of
the vector bars.
