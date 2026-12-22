# Does the math check work on unfamiliar papers?

The [selection commit](https://github.com/shivanshuag/reflowbench/commit/63ab90c) records both inputs and the [scorer revision](https://github.com/shivanshuag/reflowbench/commit/c98dfa4) before conversion. We screened seven open-access candidates and selected the published edition with the most PDF-confirmed inline formulas in multi-formula paragraphs from each of two publishers. Neither DOI nor PDF digest appeared in earlier catalog or report files. This intentionally favors dense mathematics.

| Paper | Inline formulas | Of which in multi-formula paragraphs |
| --- | ---: | ---: |
| [iScience, Elsevier](https://doi.org/10.1016/j.isci.2025.111826) | 44 | 44 in 8 paragraphs |
| [Bulletin of Mathematical Biology, Springer](https://doi.org/10.1007/s11538-025-01568-1) | 101 | 95 in 18 paragraphs |

The references use published MathML with matching surrounding prose in the corresponding PDF. That establishes a location. The PDF can still disagree with the XML or its own selectable text. Paragraphs with unsupported markup or insufficient evidence are excluded. These 145 checks sample two papers in English. They do not cover every equation, every language or either publisher as a whole.

## What changed

All three tools returned both books. On the same 435 formula comparisons, the dense check reduced unknowns from **214 to 95**. It resolved 119 cases, with 47 passing and 72 failing. The 221 cases already assessed by the earlier window check kept their verdicts. This demonstrates additional coverage on unfamiliar inputs. It does not establish that every flag is correct.

| Converter | Pass before → after | Fail before → after | Unknown before → after |
| --- | ---: | ---: | ---: |
| Calibre 9.18.0 | 7 → 20 | 62 → 104 | 76 → 21 |
| PyMuPDF with shared EPUB writer | 5 → 9 | 40 → 63 | 100 → 73 |
| Vermicell 1053a24 | 61 → 91 | 46 → 53 | 38 → 1 |

The incremental coverage was uneven. Of the 119 new assessments, 29 came from the Elsevier paper and 90 from Springer. PyMuPDF still has 73 unknowns. Comparing pass rates only among scored cases would mask this difference. The [per-formula report](math-transfer.json) preserves both verdicts, the positions of grouped formulas, source hashes and converter versions. The benchmark and Vermicell share a maintainer.

We reran the experiment with the scorer modules from the frozen revision and compared them with the current checkout using the same six EPUBs. The only difference in the reports was the module digest for the file that previously housed the historical examples. In a separate run we renamed the EPUBs and replaced all reference paragraph and formula IDs with sequential aliases. All 435 pairs of before and after verdicts matched after mapping the IDs back.

## Check the failures against the page

We inspected the seven newly flagged Vermicell formulas. They show why additional coverage and correctness need separate tests.

- **Three visible discrepancies.** On iScience PDF page 17, δ with subscript ABC became d with subscript ABC, and 0.05 and 0.1 became 0:05 and 0:1. Both the image and publisher MathML confirm the original characters. The PDF text layer already has the substitutions. See [VM-051](vermicell-findings.md#cross-publisher-check).
- **Three typeface differences.** Springer PDF pages 13 and 14 show two occurrences of k with subscript ji and one with subscript ij. The EPUB retains the letters and their subscript positions. The strict check expects the publisher’s italic mathematical alphabet. These differences alone do not establish a change of meaning.
- **One readable alternative.** On Springer PDF page 31, the printed list uses three spaced dots, as does the EPUB. The source MathML uses a single centered ellipsis. The strict comparison flags this valid rendering.

The table retains those first results. The checks above are a targeted review of one converter’s new failures. They cannot estimate precision across all verdicts. Any future tuning on these examples makes them development data.

The [notation diagnostic](math-typography.md) separates the four typography cases from the three character errors and retains all 435 strict verdicts.

## Keeping examples out of scoring

The [methodology](../METHODOLOGY.md#testing-whether-a-scoring-rule-generalizes) distinguishes source annotations, regression examples and runtime scoring. Historical examples that refer to particular documents now live in `reviewed_controls.py`. They run only when a control corpus is requested. All 40 checks in the five-document control run (28 synthetic and 12 based on corrected references) reproduced byte for byte after the move.

A [regression test](../tests/test_dense_math.py) repeats the same formula pair with English, Greek and Arabic prose. It changes graph IDs, EPUB filenames, chapter paths and XHTML IDs. The 12 combinations include a paragraph break and an intentional substitution. All retained the expected verdicts after renaming. Synthetic prose checks cannot establish how well extraction works on real multilingual PDFs.

## Where the checks still struggle

**Displaced fragments.** The [standard diagnostic](math-displacement20.json) looks for a missing contiguous run of glyphs in one formula and a matching insertion nearby. It keeps script roles and records ambiguous or duplicated fragments separately. Generated controls cover deliberate moves, deletion and duplication. In 47 candidate groups per tool on the earlier sample, there were zero uniquely attributed moves or duplicates.

An [opt-in extension](script-relocation20.json) checks for a lost script and a matching glyph attached to a prose word with the opposite script role. It requires uniquely anchored prose and checks that the neighboring formula survives intact. For a damaged fenced fraction, it verifies the surrounding formula and accounts for the full inventory of interior glyphs. The archived 20-paper run yielded one candidate in Vermicell, the [known displaced k](dense-math.md). The other two converters yielded no candidates. A candidate links the two observations and leaves the formula scores unchanged. The case informed the extension and cannot measure detection on unseen papers.

**Substituted formula images.** We reserved [eight new expressions](equation-image-holdout.json)
before testing the diagnostic. The [first replay](equation-images-first.json) contains
24 replacements, 64 faithful renderings and 40 severe crops from the same generator.
The [earlier controls](equation-images-development.json) informed development.

| Content warning on the new expressions | Replacements flagged / 24 | Faithful flagged / 64 | Crops mistaken for replacements / 40 |
| --- | ---: | ---: | ---: |
| Previous | 5 | 10 | 0 |
| New, using only the image inventory | 7 | 0 | 0 |
| New, supplied corresponding locations where available | 23 | 1 | 0 |

The inventory check looks for localized differences between otherwise similar
images. The location check can also compare an entirely different equation at
the expected position. The fixture supplies that position independently. Real
documents may lack such evidence. The location check missed a change from sine
to cosine in a limit and flagged a valid font change in a nested fraction.
These remain review leads. The separate crop check found 10 of 40 severe crops,
or 14 with the padding fallback. Neither diagnostic changes converter scores.

**Cropped formula images.** The [first synthetic validation](crop-transfer-initial.json) exposed a regression. Letting a second search ignore white margins recovered two severely cropped images and lost five earlier matches. Detection fell from 8 to 5 out of 30. This partition became development evidence. The final opt-in check tries the inferred edge only when no physical edge was detected. The original method remains the default.

| Synthetic partition | Severe crops | Original detected | With padding fallback | False crop flags on uncropped images |
| --- | ---: | ---: | ---: | ---: |
| Development | 15 | 9 | 15 | 0 / 33 |
| Earlier validation reused after revision | 30 | 8 | 10 | 0 / 66 |
| Four fresh templates | 20 | 9 | 15 | 0 / 44 |

The [final synthetic report](crop-transfer.json) includes changes of scale, layout, font, margins and image order. Each template contributes multiple related variations. The four fresh templates were held out of the revision. They are synthetic examples from the same generator. On those templates the separate visual content warning caught only 2 of 12 substitutions or replacements and flagged 4 of 32 faithful variants. A crop check cannot certify that an equation is correct.

## Replay

Use the [pinned converter setup](prospective20.md#reproduce-the-experiment), including the exact PyMuPDF build. Set `CALIBRE` to the ebook-convert executable and `VERMICELL` to the clean converter checkout. Use fresh paths for each conversion. The DOI and source links are in the [selection](math-transfer-selection.json).

```sh
root=$(mktemp -d)
python -m scripts.math_transfer --root "$root" fetch
python -m scripts.math_transfer --root "$root" convert --runs "$root/runs" \
  --calibre "$CALIBRE" --vermicell-repo "$VERMICELL"
python -m scripts.math_transfer --root "$root" score --runs "$root/runs" --out "$root/report.json"
python -m scripts.math_transfer --root "$root" score --runs "$root/runs" --meaning-diagnostics --out "$root/notation-report.json"
python -m scripts.crop_transfer --wrong-images --documents docs/equation-image-holdout.json --output "$root/images.json"
python -m scripts.crop_transfer --output "$root/crop-transfer.json"
python -m scripts.math_displacement --out "$root/math-displacement20.json"
python -m scripts.math_displacement --script-relocation --out "$root/script-relocation20.json"
```

The crop controls require the fixtures and display-crop extras and DejaVu Math TeX Gyre. The displacement replay uses the archived 20-document inputs. The first PyMuPDF subprocess launch failed to import its adapter from an isolated working directory. The rerun succeeded with the checkout on the Python path. The replay command now invokes the same adapter by absolute path.
