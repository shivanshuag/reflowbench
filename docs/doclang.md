# DocLang references for EPUB reflow

ReflowBench extension v1 pairs a [DocLang 0.12](https://github.com/doclang-project/doclang/releases/tag/v0.12.0) document with JSON files that specify which transformations preserve the intended reading experience. Standard DocLang readers can open the XML without interpreting any custom tags. The complete bundle is the unit of preservation.

For example, the German guide allows notes to move to approved locations and licenses two exact line breaks. A reader that checks only XML sequence or character distance would miss these permissions. The graph identifies the note and its callout. The policy records permitted transformations. The reader review pins the licensed boundaries.

## Contract

Each directory under `documents/<id>/` contains the following files.

| File | Role |
| --- | --- |
| `ground-truth.dclg` | Deterministic XML view of the corrected graph for interchange |
| `semantic-graph.json` | Original [semantic graph](semantic-reference.md) with stable IDs, reading-order constraints, and relationships |
| `effective-graph.json` | [Reviewed graph](element-review.md) with corrected bounds, spans, equivalents, MathML, and the evidence behind changes |
| `reflow-rules.json` | [Layer review](layer-reference.md) with per-node occurrence, representation, severity, and transformation policies, exclusions, discrepancies, and relations |
| `verification.json` | File and freeze digests and a mapping from reviewed node IDs to XML locations |

In `verification.json`, `node_locations` maps each included ID to a root-relative ElementTree path with expanded namespace names. Resolve it with `root.find(path)` on the parsed XML. An excluded ID maps to JSON `null`. Figure descriptions and positions are available in XML. The source PDF supplies the original pixels.

The archive holds the cohort lists, seals, original review stages, decisions and locks. The five-document export includes the optional reading review. The manifest records the SHA-256 of each payload file. Keep its digest separately. A hash supplied by an untrusted bundle cannot establish its provenance.

Preserve the exact bytes of signed-off JSON, including whitespace. Both the original and effective graphs are necessary to reproduce their respective freezes. Use the effective graph for reviewed content and the policy keyed by its node ID. Original reading-order constraints, scope limits, and unresolved evidence remain binding. The XML view alone cannot recover the graph. Existing scorers consume restored files through their established interfaces. Any change to the projection requires an explicit compatibility review and a new manifest.

The export contains local review content. Keep it under ignored storage. The source PDFs, editorial packs, external evidence images, publisher files, converter outputs, and replay environment remain separate. Their existing pins and access restrictions still apply.

## Reproduce the five-document migration

Use Python 3.12 and the original local review package. Install the optional [reference validator](https://pypi.org/project/doclang/0.12.0/) for the XML checks. The normal scorer has no dependency on it. Run from the repository root with unused output directories.

```sh
set -eu
python -m pip install '.[review,doclang]'
bundle=work/doclang5
restored=work/doclang5-restored
review_pin=e5bb8fece788fd9feebd8ef0b37474da0e07f8495f3b7a7a214f2dfac6e8485f
reader_pin=bba183b4a68921d7012a4cb85c5d75a5af9d43d337bd8f25246e1e35d6022ede
bundle_command() {
  python -m reflowbench.doclang_bundle "$@" --bundle "$bundle" \
    --pdf-root work/review-02/candidates/pdfs --packs-root work/pilot50/packs
}
bundle_command export --semantic-root work/semantic5 --layers-root work/layers5 \
  --review-root work/recheck5 --review-lock-sha256 "$review_pin" \
  --reader-root work/read5 --reader-lock-sha256 "$reader_pin"
for xml in "$bundle"/documents/*/ground-truth.dclg
do
  doclang validate "$xml" --spec-version 0.12 --strict-xsd-version-attr
done
manifest_pin=0d267983b81c80d07e0ce35e9dd8e5f754c49d280a0b0dbd226cf60833e8cb83
bundle_command verify --manifest-sha256 "$manifest_pin"
bundle_command restore --manifest-sha256 "$manifest_pin" --output "$restored"
python -m scripts.doclang_parity --restored-root "$restored"
```

For another reviewed cohort, use the digest retained from its own trusted export. Verification can also take the same original input arguments as export to regenerate the expected bundle. Restore validates the projection and frozen inputs before publishing a new tree. It leaves the original review directories in place.

## What the migration checks

The five-document cohort covers 36 pages. Each reviewed ID has an explicit disposition. Deliberately omitted print furniture and separators stay in the graph and policy record. They contribute no reading text.

| Document | Reviewed IDs | Included | Excluded |
| --- | ---: | ---: | ---: |
| Queensland banana poster | 58 | 58 | 0 |
| German licensing guide | 131 | 119 | 12 |
| French licensing diagram | 27 | 27 | 0 |
| PLOS mathematics paper | 376 | 364 | 12 |
| Arabic–English story | 54 | 38 | 16 |
| Total | 646 | 606 | 40 |

For math, the half-open offsets in the corrected graph identify the source substring to replace. A table span uses the cell's own row, column, and offsets. For 79 of the 136 table formulas the reviewed expression differs from that substring. A cell can contain flattened characters such as `c1` where the reviewed expression is `c_{1}`. The XML derives LaTeX from the reviewed Presentation MathML. The sidecar retains the original cell text, exact spans, and publisher MathML. The projector supports the constructs exercised by this cohort and rejects unsupported MathML elements. New document types and languages will need coverage checks before adoption.

### Migration results

All five exports passed the upstream XSD and Schematron validators. All 606 included IDs resolved to distinct elements with the same normalized bounds. All 63 restored reference and review files matched their source bytes. Both replay passes matched all five published reports byte for byte.

The paper contains 218 inline formulas and 23 display formulas. All 241 projected LaTeX expressions rendered in KaTeX 0.16.22 with strict errors enabled. In equation (20), the exact solution retained the full denominator in `\frac{{e}^{2t}-1}{{e}^{2t}+1}`. Successful rendering alone cannot establish mathematical equivalence.

XML follows physical pages, with the graph's order constraints applied within each page. One constraint crosses pages in reverse. In the paper the competing-interest statement on page 2 precedes the abstract heading on page 1 in the editorial graph. The graph preserves this rule for scoring. XML sequence by itself would give a different order.

The [parity script](../scripts/doclang_parity.py) compares both the original and restored inputs with the published [semantic](semantic5.json), [content](layer-content5.json), [object](layer-objects5.json), [effective](effective5.json), and [reading](reading5.json) reports. It reuses the pinned converter artifacts, rendering observations, and reader decisions. It tests preservation of the benchmark results. It does not run converters or conduct another independent review.

The [five-document placement review](placement5.md) adds optional, source-bound alternatives and checks for missing content and incorrect order.
