# Did the text survive, and does it read continuously?

The [frozen comparison](prospective20.md) found a large difference in complete text matches. The new checks explain how much of that difference came from printed line breaks. All audits use the same archived files. This is follow-up analysis on known examples. It does not replace the prospective results.

**The clearest difference was paragraph flow.** On shared titles, all three tools kept the words recoverable in at least 89% of sampled passages. The proportion with both recoverable words and confirmed flow was 87% for Vermicell, 12% for Calibre and 10% for PyMuPDF. This comparison excludes nine titles Vermicell declined. Screen fit and math need separate checks.

## Reading a paragraph

The same 11 EPUB titles were available from all three tools. The other nine were refusals from Vermicell. Across 342 source passages in the shared titles, the following columns count different properties of the **same passages**.

| Tool | Original literal match | Content recoverable | Recoverable but split | Recoverable and flow passed |
| --- | ---: | ---: | ---: | ---: |
| Calibre | 136 | 307 | 252 | 40 |
| PyMuPDF | 140 | 320 | 287 | 33 |
| Vermicell | 315 | 320 | 6 | 298 |

A passage can contain every word and still start a new paragraph at every printed line. A recovered passage can also be merged, reversed or too uncertain for the flow check. Consequently, the last two columns need not add up to the second measurement.

To recover a word, the audit checks the original PDF for a line-ending hyphen and verifies the characters on both sides against the reference. The rest of the passage must match, including word boundaries and case. A visible hyphen still survives in 167 recovered Calibre passages, 84 PyMuPDF passages and five Vermicell passages. The audit records these separately because the hyphen can appear in the middle of a line when the reader resizes text.

The [passage evidence](passage-audit20.json) preserves the original verdict, the new verdict and the reason. Six Vermicell passages have confirmed case changes in article 0315512. Ten more retain a partial literal mismatch. Neither a partial match nor an unknown proves that material is missing.

## Reading an equation

The [inline math controls](math-windows20.json) keep the formula and its location separate from the surrounding paragraph's flow. Placing native MathML in neighboring paragraphs reduced the earlier check from 78 to 47 confirmed intact formulas. It also reduced detection of numeric substitutions to 47. The revised check finds all 78 intact formulas and rejects all 78 substitutions in both layouts. Duplicate or competing contexts cannot earn a new pass.

The audit also checks plain text across adjacent paragraphs when the surrounding words identify a unique, bounded formula location. Finding the right characters in that location still leaves the structure to check. For example, in article 0337887 the check recognizes intact α and γ in both Calibre and PyMuPDF. In Calibre it also finds the characters of a₂ but detects the lost subscript in a2.

| Joint verdict on 78 real inline formulas | Passed before → after | Failed before → after | Unknown before → after |
| --- | ---: | ---: | ---: |
| Calibre | 4 → 6 | 30 → 36 | 44 → 36 |
| PyMuPDF | 6 → 8 | 30 → 37 | 42 → 33 |
| Vermicell | 34 → 34 | 20 → 20 | 24 → 24 |

All 17 newly assessed cases were previously unknown. No previously scored case changed verdict. A joint pass requires the right location, characters and structure. A failure in any of the three is enough for a joint failure. The remaining unknowns include altered surrounding prose and textual formulas split across paragraphs. The controls exercise specific defects and cannot establish general mathematical equivalence.

One paper accounts for **79 of the 93 unknowns**. Article 0337893 contains 40 of the 78 formulas. Across the three tools the check resolved 41 of its 120 outcomes, compared with 100 of 114 for the other papers. The missing evidence is concentrated enough that comparing only the assessed formulas can give a misleading impression.

In that article, 67 of the 79 [unresolved cases](math-unknown-0337893.json) lack enough neighboring prose on both sides for local matching. Paragraph 31 contains 21 inline formulas and accounts for 53 unresolved outcomes across the three tools. Two neighboring formulas have only whitespace between them. The check cannot use that whitespace to identify where one ends and the next begins. The [dense math follow-up](dense-math.md) uses the surrounding sentence to locate groups and checks which individual formula boundaries are unambiguous.

### When different notation is valid

The window check preserves two [known false alarms](prospective20.md#what-did-the-failure-audit-find) among Vermicell’s 20 failures. A [separate replay](math-roles20.json) uses the same [two reviewed source annotations](inline-math-roles.json) for every tool. One identifies a named numerator, the other a conditional bar. Each is tied to the exact publisher source, reference and formula. The replay looks for a unique location before considering an alternative.

| Reviewed expression | Calibre | PyMuPDF | Vermicell |
| --- | --- | --- | --- |
| MI equals Deviance divided by the product 2N | Reordered text, denominator absent at location | Location uncertain | Accepted `MI=Deviance/(2N)` |
| H of CEP conditional on SEP | Missing bar at location | Missing bar at location | Accepted `H(CEP∣SEP)` |

The replay checks text and script markup. It cannot verify arbitrary CSS styling or guarantee clean surrounding prose. For example, [VM-048](vermicell-findings.md#follow-up-reading-audit) records an extra bar outside a formula.

The accepted fraction still needs the parentheses around `2N`. The second formula still needs a conditional bar between the same two arguments. With only these two corrections, Vermicell would have **36 passes, 18 failures and 24 unknowns**. Other failures may need review too. The annotations came from investigating these examples, so the replay cannot estimate the frequency of false alarms on new papers.

## Reading an equation stored as a picture

For [equation (22) in the development article](https://doi.org/10.1371/journal.pone.0337884), two [blind readers](reader-challenge.md) saw a clipped expression. The old image comparison left it unassessed. The [crop diagnostic](display-crop5.json) now flags the stored strip in the Vermicell EPUB. The matching region contains **16.1% of the ink** in the reviewed PDF equation crop. This measures image coverage. It cannot estimate how much mathematical meaning survived.

The check looks for strokes cut at an image boundary, aligns the image against reviewed display crops at two resolutions and requires a strong, distinct match with substantial loss outside the matching window. A strongly matching complete raster suppresses a partial match. The audit found one lead in the 14 saved EPUBs. Native equations, unsupported image layouts, crops that leave no cut strokes and ambiguous matches can go undetected. An unflagged image has no automatic fidelity guarantee.

## Reading at different sizes

The [screen audit](viewport-audit20.json) replayed 204 settings on 51 EPUBs. The per-document failure counts matched the frozen results, with 58 failures overall. Every failure involved text extending outside the viewport. In 57 there was also horizontal chapter overflow. The probe found no failed text scaling, broken images or clipping events in this run. The clipped equation above was already incomplete inside the stored image, so its bounding box could still fit.

| Failures in 11 shared titles | 360 px normal | 360 px doubled | 800 px normal | 800 px doubled |
| --- | ---: | ---: | ---: | ---: |
| Calibre | 3 | 10 | 0 | 1 |
| PyMuPDF | 5 | 10 | 0 | 1 |
| Vermicell | 10 | 10 | 0 | 7 |

Of 2,842 text runs extending outside the screen, 1,647 looked like URLs. These appeared in 49 of the 58 failed settings. Ordinary text accounted for 660 runs across 29 settings. Other links accounted for 264 runs across 33 settings. A single setting can contain several categories. A long address can produce many runs, so these are clues for debugging, not reader impact scores.

The most frequent category was ordinary text for Calibre (588 of 1,123 runs) and URL-like text for PyMuPDF (675 of 737) and Vermicell (565 of 982). All 130 runs classified as table content came from Vermicell, across four settings. These classifications describe what extended past the edge. Finding the layout rule responsible requires inspecting the EPUB.

## Replay

Use the archived inputs for the [five-document calibration](calibration5.md) and the [20-document prospective comparison](prospective20.md). The following commands leave the frozen scores intact. Use a new output directory on each run.

```sh
python -m pip install '.[review,display-crop]'
out=$(mktemp -d)
pin=$(sha256sum docs/prospective20.json | cut -d' ' -f1)
fit=$(sha256sum docs/prospective20-fit.json | cut -d' ' -f1)
python -m scripts.passage_audit --out "$out/passage-audit20.json"
python -m scripts.display_crop --out "$out/display-crop5.json"
python -m scripts.math_roles --results-sha256 "$pin" --out "$out/math-roles20.json"
python -m scripts.math_unknowns --id plos-one-0337893 --out "$out/math-unknown-0337893.json"
python -m scripts.math_windows --text-prose-windows --results docs/prospective20.json --results-sha256 "$pin" \
  --out "$out/math-windows20.json"
REFLOWBENCH_CHROME_STARTUP_SECONDS=300 python -m scripts.viewport_audit \
  --results docs/prospective20.json --results-sha256 "$pin" --fit-sha256 "$fit" \
  --attribute-text-overflow --out "$out/viewport-audit20.json"
```

Browser observations depend on the renderer, fonts and system environment. Compare the reported browser version and per-document parity as well as the totals. Source passages and rendered images remain local.
