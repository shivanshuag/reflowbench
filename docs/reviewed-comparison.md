# Model-reviewed editorial comparison

The local pilot measures two converters against the same frozen source bundles.
A bundle contains the exact PDF, a UTF-8 transcription, an editorial plan, source
evidence, and a separate model verification record. A verification record pins
those artifacts, the editorial specification, and any publisher sources. It
records checks for every PDF page, the disposition and basis of each review
layer, exceptions, and disputes. The comparison gives no human or official
approval. Locally asserted model independence describes the review process.
Hash validation checks the reviewed bytes and the coverage record.

With the review extra installed, run these commands from the repository root.
Replace the directory variables as needed. Keep the printed digest for the
comparison, since it verifies the freeze manifest as well as its inputs.

```bash
common=(--packs "$PACKS" --pdfs "$PDFS" --publisher "$PUBLISHER" --manifest "$MANIFEST")
python -m scripts.reviewed_comparison "${common[@]}" freeze "${IDS[@]}"
python -m scripts.reviewed_comparison "${common[@]}" compare \
  --freeze-sha256 "$DIGEST" \
  --baseline "$BASELINE" --baseline-version "$BASELINE_VERSION" \
  --candidate "$CANDIDATE" --candidate-version "$CANDIDATE_VERSION" \
  --out "$REPORTS" --public "$PUBLIC_SUMMARY"
```

The publisher directory holds optional `ID.html` and `xml/ID.xml` evidence.
A pack can also include `publisher-diagram.pdf` or a `math-verification.json`
formula audit. The audit cross-checks its PDF, reference, evidence, plan, and
publisher JATS hashes. Omit `--publisher` when
there are no HTML or JATS inputs. The comparison requires either an EPUB or
an explicit refusal for each converter and document. Store a refusal in
`ID.refusal.json` with the document `id`, `refused: true`, and a nonempty
`reason`. The script also recognizes paired Vermicell `ID.report.json` and
`ID.log` refusal artifacts.

The exploratory paired bin includes documents returned by both converters. The
exploratory all bin
includes refusals as full reference deletions, so it reflects both conversion
coverage and agreement on returned text. The verified-transcription paired and
all bins additionally require that the model verified source identity,
transcription, and retention and reading order, and recorded zero disputes.
Exceptions and layer statuses still qualify the scope of those counts. Raw and
editorial edit counts are
reported separately against their own character denominators. If any alignment
is bounded, the corresponding sum is an upper bound. The full per-document
editorial reports stay local because they contain source and converter text.
The optional public summary records hashes, scope statuses, and counts.

Read the edit counts alongside the withheld or out-of-scope layers and the
exception and dispute counts. Linearized math contributes only a literal
notation proxy. These counts cannot establish mathematical equivalence,
layout or image fidelity, accessibility, or a single official ranking.
