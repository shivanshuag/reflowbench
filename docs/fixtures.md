# Synthetic fixtures

The standard fixture generator and the [layout fixture generator](layouts.md)
produce thirteen short original documents with logical-order UTF-8
transcriptions and paired EPUB 3 controls. The generators encode the
transcriptions and EPUBs from the authored content independently of the PDF
renderer and its text layer. The PDFs include selectable text.

On Ubuntu 24.04, install the fonts and the optional Python dependency, then
generate a corpus in a directory of your choice.

```sh
sudo apt-get install fonts-noto-core fonts-droid-fallback
python -m pip install '.[fixtures]'
python -m reflowbench.fixtures --out corpus
```

The corpus manifest is `corpus/manifest.jsonl`. Its relative paths point into
`pdfs/` and `references/`. Each ID also has an EPUB in both
`reference-epubs/` and `mutated-epubs/`. Score these controls as a baseline and
candidate to exercise the benchmark independently of any PDF-to-EPUB converter.

| Fixture | PDF feature | Mutation in the paired EPUB |
| --- | --- | --- |
| `latin-accents` | French diacritics and typographic shaping | Removes marks in a sentence |
| `arabic-english` | Arabic paragraphs and an inline English sensor ID | Reorders Arabic phrases around the sensor ID |
| `persian-numerals` | Right-to-left Persian prose and Persian digits | Transposes digits in a time |
| `devanagari-notice` | Hindi combining marks and conjuncts | Drops marks and changes a conjunct in a word |
| `cjk-notice` | Narrow Chinese text with continuous line wrapping | Removes a character from a Chinese number |
| `nested-bay-table` | A 2 × 2 readings table inside the first row of a 2 × 2 bay table | Replaces the inner grid with text blocks in the same order |
| `nested-spanned-table` | A 3 × 2 calibration table inside an outer cell spanning two rows | Replaces the inner grid with text blocks in the same order |
| `inline-matrix-transpose` | A 2 × 2 matrix with nested indices and a raised transpose marker | Places the transpose marker on the baseline |
| `force-equation` | Display equation | Substitutes the multiplication operator |
| `station-table` | Captioned table with units and decimal values | Swaps measurements between two labeled rows |
| `two-column` | Two physical columns with four ordered passages | Interleaves passages from the two columns |
| `heading-structure` | Heading and narrative copy | Changes the heading to a paragraph while preserving the text |
| `raised-units` | Superscripts in area and volume units | Swaps the superscript digits |

## Reproducibility

Generation uses Typst 0.15.2 and fixed PDF and EPUB metadata. Two runs with the
same toolchain and font bytes produce the same corpus. Font package versions
may vary by operating system, which can alter layout, font subsets, and PDF
checksums. The manifest always records each generated PDF's SHA-256. The
generator only loads the named font files and Typst's bundled fonts. Use
`--font-root` to supply the same relative font layout outside
`/usr/share/fonts/truetype`.

The verified Ubuntu package versions are `fonts-noto-core 20201225-2` and
`fonts-droid-fallback 1:6.0.1r16-1.1build1`. These are the corresponding font
file SHA-256 checksums.

| Relative font path | SHA-256 |
| --- | --- |
| `noto/NotoSans-Regular.ttf` | `89c3c497f618fdaa0b2d1e98fef93582f28c71debd2c4a8cdf41f190ced2909d` |
| `noto/NotoSans-Bold.ttf` | `e83493c945848ecd4a9ad0f6d19164541a0d3e23a9c952304a00a46e00272ac5` |
| `noto/NotoSansArabic-Regular.ttf` | `504d7407d86875acf7d04dfaa0fd7524d0b8797723bc4aa18022f29db25b0b6e` |
| `noto/NotoSansDevanagari-Regular.ttf` | `79a470365ccb210fa3c7d8d8ff2e005ef9d983cfd067f735a0caf7e15070ca9f` |
| `droid/DroidSansFallbackFull.ttf` | `acb6440a713d880a13a21b468ba7cd43f5a2b2934972e51be791c880730777b8` |

## Licences

ReflowBench's original fixture content and code are available under
[Apache-2.0](../LICENSE). The generated PDFs use embedded subsets of Noto Sans,
Noto Sans Arabic, and Noto Sans Devanagari under the SIL Open Font License 1.1,
Droid Sans Fallback under Apache-2.0, and New Computer Modern Math under the
GUST Font License. The EPUBs use reader fonts. [Noto font licence](https://github.com/notofonts/noto-fonts/blob/main/LICENSE),
[Droid font notice](https://android.googlesource.com/platform/frameworks/base/+/android-6.0.1_r16/data/fonts/NOTICE),
[New Computer Modern font and licence](https://ctan.org/pkg/newcomputermodern).
