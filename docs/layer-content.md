# Editorial text occurrence pilot

The scorer measures how many reviewed text occurrences it can locate in the EPUB spine. It uses the final six-layer policies and the frozen semantic graph. The report pins the layer freeze, the matrix, each source PDF and review graph, and the corresponding converter artifact. The pilot covers five corpus documents and three converters.

## Replay

Run from the repository checkout with the local artifacts in the default directories. The command creates a new JSON file and requires an unused output path.

```sh
python -m reflowbench.layer_content \
  --freeze-sha256 7004d1575fe53b4a000b98809c7c3d3f5a4fab24b83adce8d5c5e0aaf0f220ca \
  --out /tmp/layer-content5-replay.json
```

The runner verifies the layer freeze and its bound semantic reference and checks PDF, editorial reference, plan, evidence, and converter artifact digests against the matrix. The [published replay](layer-content5.json) contains counts, statuses, and pins.

## Scoring

Inline XHTML markup preserves text continuity. Block boundaries and explicit breaks contribute line boundaries. The scorer looks for whole text passages using Unicode letters, numbers, and combining marks when checking word boundaries. Matching stays within each spine item. Hidden elements and navigation are skipped according to the EPUB text reader.

- **Strict** requires the exact text sequence in the extracted spine.
- **Licensed** applies only the relevant node's explicit lexical transforms. Unicode normalization uses NFC. Line-wrap adjustment folds line boundaries and nearby indentation into a space. Whitespace normalization folds whitespace runs when expressly licensed. Soft hyphens are removed when licensed. The combination of soft-hyphen removal and line-wrap adjustment also permits a discretionary break inside a word. Case, hard hyphens, mathematical glyphs, and Arabic vowel marks retain their distinctions.
- **Expected, matched, and missing** count occurrence quotas by policy severity. Passages claim nonoverlapping spans, with precedence for longer passages and then fewer allowed transforms and greater severity when passage lengths tie. Each physical span satisfies at most one quota. An inline formula or note reference is outside the text quotas. A parent passage can still contain its characters.
- **Surplus and excluded candidates** identify extra nonoverlapping matches after filling the quotas and exact lines of reviewed excluded text. These counts flag evidence for inspection. They support neither a general precision estimate nor a complete inventory of unwanted content. Unavailable canonical text and unsupported text representations are tracked separately from the denominators.
- **Provisional** records a result when a relevant text scope is blocked or the semantic freeze contains inherited deferrals. Refused, empty, or unreadable EPUBs have artifact status without occurrence counts.

## Pilot results

| Converter | Verified documents | Strict matched / expected | Licensed matched / expected | Provisional strict and licensed | Refusals |
| --- | ---: | ---: | ---: | --- | ---: |
| Calibre | 4 | 105 / 205 | 125 / 205 | 26 / 110 and 37 / 110 | 0 |
| PyMuPDF | 4 | 61 / 205 | 126 / 205 | 17 / 110 and 65 / 110 | 0 |
| Vermicell | 3 | 112 / 179 | 120 / 179 | 54 / 110 and 58 / 110 | 1 |

The verified denominators vary with artifact availability. The provisional results cover one document for each converter.

Matching uses DOM text and deterministic span allocation. Overlapping candidate passages can compete for the same evidence, and the scorer does not infer textual equivalence beyond the listed transforms. A matched passage can appear in an unexpected location. A missing match can reflect a split across spine items or an unsupported representation. CSS visibility, image text, reading order, MathML equivalence, and prose constraints require their own evidence. The severity counts carry no combined weights or corpus-level converter ranking.
