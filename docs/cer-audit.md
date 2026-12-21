# Character error audit for the first-five pilot

The Vermicell `1053a24` comparison uses unit-cost Levenshtein distance between the frozen editorial target and normalized selectable EPUB text. Each count below gives edits divided by reference characters. The audit reproduces the legacy counts from the local reports and then changes one feature of the input strings at a time to examine how the metric responds. The substitutions and moves are diagnostics on those strings. The published comparison still uses the original inputs. [Vermicell findings](vermicell-findings.md) · [Editorial comparison method](reviewed-comparison.md)

| Document | Legacy edits / reference characters | Diagnostic edits / reference characters |
| --- | ---: | ---: |
| `civic-qld-intensive` | 1,377 / 2,808 | 718 / 2,808 after moving one implementation block |
| `civic-qld-banana` | 2,456 / 4,083 | 2,319 / 4,083 after deleting repeated case labels |
| `hal-licenses-slides-fr` | 1,511 / 2,541 | 1,080 / 2,541 after moving the licence list and its associated prose |
| `plos-one-0337884` | 6,637 / 25,393 | 4,754 / 23,505 after removing formula text for 18 reviewed displays from the target, then 3,869 / 23,505 after reordering front matter in the output |
| `sbc-0087-ar-en` | 996 / 996 | Explicit refusal with zero output characters |

Whitespace-token overlap counts the common occurrences with multiplicity and ignores order. It cannot verify phrases, numeric associations, or geometry.

- **Youth justice.** Output shares 396 of 397 reference tokens. Moving the intact implementation block starting at `p001-r029` to just before `p001-r036` leaves both string lengths unchanged and reduces the distance by 659 edits. The output block originally ends just before the opening of `p001-r008`. Map labels remain scattered in the reach prose. The residual also includes interleaving and association problems elsewhere on the page.
- **Banana.** Output shares 579 of 591 reference tokens despite interleaving lines across the case studies. Target units `p001-r006`, `p001-r018` and `p001-r028` supply one heading per case. The output has 11, 10 and 11 colon-terminated repetitions, respectively. Keeping the first occurrence of each and deleting the other 29 together with their following spaces removes 406 output characters and lowers the distance by 137 edits. This particular deletion changes the global alignment. The 137 measures the net effect of the simulation and leaves 2,319 edits, with interleaving still present.
- **HAL licence guide.** Output shares 222 of 373 reference tokens. All 13 selectable target phrases occur exactly with an order difference. Moving the suffix starting at `p001-r008` before the first deposit case, `p001-r020`, preserves all characters and reduces the distance by 431 edits. The other 14 target units have raster counterparts, including labels and comparison or contact content. Five panels are only partially legible. This raster content can be visually present while absent from text selection and accessibility.
- **PLOS.** The existing image review identifies 18 otherwise visually faithful numbered displays with no selectable formula text. The simulation removes only the linearized formula text for those displays from the target and retains their numbers. This removes 1,888 reference characters and changes the distance by 1,883 edits. The next simulation examines VM-016. It moves the opening article block before the extracted publication sidebar and joins the split copyright and disclosure block before the abstract. The output length stays at 22,788 characters, and the distance falls by another 885 edits. The five displays with separate fidelity findings remain in scope. The residual mixes several effects, including notation, placement and text differences.
- **Arabic–English book.** The all-document tally treats refusal as full reference deletion. The EPUB-specific reading order, text selection and accessibility properties could not be evaluated because the converter produced no EPUB.

Run the audit from the repository root with the pinned local reports available.

```bash
python -m scripts.cer_audit work/first5/comparison
```

The script checks each report's SHA-256, independently recomputes the exact character counts for both runs, and prints aggregate diagnostics for Vermicell. The input reports stay local because they include source and converter text.
