# Round 58 story prose coverage

The eight story PDFs were outside the Round 56 blinded review draw. This
supplement breaks down the same automated prose verdicts using the locked
story reference labels and monolingual selection metadata. The replay
verified source PDFs, publisher HTML, emitted EPUBs and refusal artifacts,
then reconciled the baseline and revised verdict counts and unavailable
passages for every story and converter. The sample contains one PDF per
primary language and seven bilingual PDFs with English companion text.
[Round 56 results](round56-results.md) · [Coverage data](round58-stories.json)

Each converter cell shows **passed / failed / unknown / refused** for the
revised prose check. PDF-text and publisher-only counts describe the
references. Publisher-only passages use the publisher translation on a page
aligned by its English companion. The same passage rules apply to all three
converters. Unverified output earns zero passes, and refusals remain separate
from unknown verdicts. Exclusions fall outside the verdict counts.

| Language and role | PDF text | Publisher only | Excluded | Calibre | PyMuPDF | Vermicell |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Amharic (am), primary | 7 | 0 | 0 | 7 / 0 / 0 / 0 | 7 / 0 / 0 / 0 | 7 / 0 / 0 / 0 |
| Arabic (ar), primary | 0 | 8 | 0 | 0 / 0 / 8 / 0 | 0 / 0 / 8 / 0 | 0 / 0 / 0 / 8 |
| Bengali (bn), primary | 0 | 9 | 0 | 0 / 0 / 9 / 0 | 0 / 0 / 9 / 0 | 0 / 0 / 0 / 9 |
| Plains Cree (crk), primary | 25 | 0 | 0 | 25 / 0 / 0 / 0 | 25 / 0 / 0 / 0 | 21 / 0 / 4 / 0 |
| Dinka (din), primary | 9 | 0 | 0 | 9 / 0 / 0 / 0 | 9 / 0 / 0 / 0 | 8 / 0 / 1 / 0 |
| Hindi (hi), primary | 6 | 0 | 5 | 6 / 0 / 0 / 0 | 6 / 0 / 0 / 0 | 6 / 0 / 0 / 0 |
| Ukrainian (uk), primary | 7 | 0 | 0 | 7 / 0 / 0 / 0 | 7 / 0 / 0 / 0 | 7 / 0 / 0 / 0 |
| Cantonese (yue), primary | 7 | 0 | 0 | 4 / 0 / 3 / 0 | 4 / 0 / 3 / 0 | 7 / 0 / 0 / 0 |
| English (en), companion | 58 | 0 | 0 | 58 / 0 / 0 / 0 | 58 / 0 / 0 / 0 | 41 / 0 / 0 / 17 |

The reference includes 119 passages with PDF text evidence and 17 with
publisher-only evidence. It excludes five unconfirmed Hindi passages and 25
English passages from the HTML companion to the monolingual Plains Cree
PDF. Calibre and PyMuPDF passed every included English passage, including
the English halves of the Arabic and Bengali editions. All 17 primary
passages from those editions remained unknown in both EPUBs. Vermicell
refused both PDFs, leaving 34 passages unavailable across the two language
halves. Among PDF-attested primary passages, the unknowns were Cantonese
for Calibre and PyMuPDF and Plains Cree and Dinka for Vermicell.
[Reference lock](round56-lock.json) · [Paired replay](round56-paired.json)

## Direct inspection

The five Vermicell unknowns in the table were checked against the publisher
and selectable EPUB text. The converter dropped a repeated Plains Cree
story refrain on PDF pages 5, 9, 13 and 26 as running furniture. It also
joined the first three words of a Dinka passage on page 2 by omitting two
spaces. Calibre and PyMuPDF preserved those passages. These observations
leave the archived unknown counts as recorded.
[VM-064 and VM-065](vermicell-findings.md#illustrated-story-prose)

For the six Cantonese unknown verdicts, both Calibre and PyMuPDF matched the
PDF text layer verbatim after whitespace folding. On each page below, a
Kangxi radical occurred in the PDF text layer at the position of a unified
ideograph in the publisher HTML. Both forms share an NFKC representation.
Vermicell matched the HTML forms. The different reference and PDF text-layer
forms account for the six unknowns, which remain as recorded.
[Cantonese PDF](https://lidastories.net/media/editions/bilingual/yue-en/0019_family-bilingual_yue-en.pdf) · [Publisher HTML](https://lidastories.net/canada/stories/yue/0019/)

| PDF page | Publisher HTML and Vermicell | PDF text layer, Calibre and PyMuPDF |
| ---: | --- | --- |
| 2 | U+4EBA | U+2F08 |
| 5 | U+8001 | U+2F7C |
| 8 | U+5973 | U+2F25 |

This supplement audits selectable prose. Story illustrations and reader
rendering are outside its scope.

## Reproduce

Use the [Round 56 environment](round56.md#rebuild-the-references) with the
archived source and run directories and a fresh output path.

```sh
python -m scripts.story_coverage \
  --selection docs/round56-selection.json --lock docs/round56-lock.json \
  --paired docs/round56-paired.json \
  --paired-sha256 2d39beb5ccf4c5d9bd8db86ac9248a7d2de2e5c0166efa5a0ff58e4ea18c917c \
  --sources "$ROOT/sources" --runs "$ROOT/runs" --output "$OUT/stories.json"
cmp docs/round58-stories.json "$OUT/stories.json"
```
