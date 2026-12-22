# Round 57 supplementary prose compatibility

Round 57 replays the Round 56 converter artifacts and records supplementary evidence for a narrow compatibility case. A complete, selectable prose passage can qualify when standalone U+00B5 MICRO SIGN and U+03BC GREEK SMALL LETTER MU differ. The report retains the original and revised Round 56 verdict for each candidate and records the candidate counts separately.

The check uses the established NFC, layout and Latin ligature rules. It requires one complete occurrence and checks competing claims across the document. It excludes attached units, identifier and arithmetic contexts, explicit comparisons of characters, and passages that cross protected markup such as code, subscripts, superscripts or math. A literal partial or bounded damage verdict can qualify only if the complete comparison accounts for the discrepancy. The comparison inspects EPUB spine markup and inline visibility declarations. It does not render the EPUB or evaluate the CSS cascade. Similar-looking characters can still denote distinct values in technical or editorial contexts.

This is a development set. Any scoring rule based on the diagnostic needs validation on unseen material before adoption.

## Results

The replay verified 75 converter artifacts across 25 documents. The common scored cohort contains 23 documents. Two documents contained either code point in the reference prose and received a per-passage replay. Every candidate came from one French statistics book in the common cohort.

| Converter | Candidates with revised failed verdict | Candidates with revised unknown verdict | Total candidates |
| --- | ---: | ---: | ---: |
| Calibre | 0 | 0 | 0 |
| PyMuPDF | 0 | 0 | 0 |
| Vermicell | 18 | 12 | 30 |

The [machine-readable report](round57-compatibility.json) lists the passage IDs, frozen verdicts and SHA-256 bindings. The 18 failed cases and 12 unknown cases retain the same verdict in both Round 56 evaluations.

This test examines only the micro sign and Greek mu. A zero means that
this particular rule found no candidates. The [story audit](round58-stories.md#direct-inspection)
also found differences between Cantonese PDF and publisher characters
that affected Calibre and PyMuPDF. Both investigations retain the frozen
scores. A future trial should include multiple scripts and cases where the
distinction between similar glyphs carries meaning.

## Reproduce

Set `RB56` to the local Round 56 data directory and `OUTPUT` to a new path for the report. Use the Round 56 PyMuPDF version and the source and converter inventories pinned by the selection, lock and paired report.

```sh
python -m scripts.compatibility_replay \
  --selection docs/round56-selection.json \
  --lock docs/round56-lock.json \
  --sources "$RB56/sources" \
  --runs "$RB56/runs" \
  --paired docs/round56-paired.json \
  --paired-sha256 2d39beb5ccf4c5d9bd8db86ac9248a7d2de2e5c0166efa5a0ff58e4ea18c917c \
  --output "$OUTPUT"
```
