# ReflowBench

ReflowBench compares the selectable text and annotated structure of
reflowable EPUBs against shared references. The initial v0.1 scope covers
paired scoring, a corpus registry, a converter runner, and synthetic
controls. The synthetic cases check that the scorer detects deliberate
damage. They provide no ranking of converters.

The [comparison protocol](docs/reassessment-protocol.md#fair-comparisons-after-round-56)
explains how we account for refusals, weight documents and validate new checks.
The [latest comparison](docs/round56-results.md) covers [25 PDFs in ten languages](docs/round56.md)
and three converters. The [language breakdown](docs/round58-stories.md) separates each
story's primary language from its English companion. Follow-up checks for
[Unicode variants](docs/round57.md) and [figure margins](docs/round59-figures.md)
leave the published scores unchanged.

The [revised checks](docs/reassessment.md) revisit two false alarms and
unknowns across 45 PDFs. The [table and figure audit](docs/structure-transfer.md)
separates surviving text, native table structure and verified image copies.

The [25-document comparison](docs/fresh25.md) shows how often prose, paragraph
flow and inline math survived in three converters. It reports refusals and
unknowns alongside an independent sample of PDF and EPUB checks.

The [cross-publisher check](docs/transfer.md) tests the frozen math scorer
on two new papers and records both successful detections and false alarms.

The [dense math comparison](docs/dense-math.md) follows adjacent formulas
through all three converters and shows where scripts and operators moved.

The [reading audit](docs/reading-audit.md) shows why an EPUB can preserve
the words while splitting almost every paragraph. It also checks formula
structure, cropped equation images and text that runs off the screen.

The [prospective test](docs/prospective20.md) reports text, paragraph flow,
inline math and screen fit on 20 new PDFs. A [historical replay](docs/validation20.md)
checks 20 additional reviewed documents across 18 publishers.

The [calibration report](docs/calibration5.md) checks inline math, tables, figures,
reading order and navigation on 14 EPUBs, with a command for new conversions.

The [five-document reading pilot](docs/reading5.md) compares selectable text,
prose flow, screen fit, and task-level checks on the same conversions.

The [DocLang extension](docs/doclang.md) packages the five corrected references
with their EPUB reflow rules, evidence links, and sealed review history.

## Quickstart

Use Python 3.12 or newer. Fixture generation requires the fonts listed in
the [fixture guide](docs/fixtures.md). On Ubuntu 24.04, install
`fonts-noto-core` and `fonts-droid-fallback`.

From a fresh checkout, generate the corpus and pair the reference EPUBs
with their deliberately mutated counterparts.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install '.[fixtures]'

python -m reflowbench fixtures --out work/corpus
python -m reflowbench registry validate work/corpus/manifest.jsonl
python -m reflowbench registry pair work/corpus/manifest.jsonl \
  work/corpus/reference-epubs work/corpus/mutated-epubs \
  --out work/pairs.jsonl
python -m reflowbench compare work/pairs.jsonl \
  --out work/mutation-report --fail-on-regression
```

The last command should exit **2** because the controls intentionally
regress. The comparison exits **0** on a completed run with no gate
failure, or **1** on a scoring or output error. Invalid CLI arguments also
exit **2**, with a usage error. A completed regression gate writes
`summary.md`, `summary.json`, `results.jsonl`, and `regressions.json` in the
report directory. Use a fresh report directory for each comparison.

To compare converter runs, follow the [runner contract](docs/runner.md), pair
their outcomes with the same corpus, and score the resulting manifest. Pass both
`--before-label "Current build"` and `--after-label "Candidate build"` to record
the run names in the summaries and include a per-document character error rate
table in `summary.md`. Each row includes edits and reference characters, and
marks refusals explicitly.
Review the overall and paired results alongside language, script, direction,
type, tier, and multilingual facets. See the
[metric definitions](docs/metrics.md) and [corpus format](docs/corpus.md).

## Public PDF catalogs and controls

The [catalog guide](docs/catalog.md) explains the download metadata, checksums,
and licence evidence for candidate PDFs. The [alternate-source audit](docs/source-audit.md)
records publisher-source availability and the draft pilot results. The [edition alignment pilot](docs/edition.md)
compares pinned publisher sources against the candidate PDF text layers. See the source notes for
[books and long-form documents](corpus/books.md),
[research papers](corpus/papers.md),
[non-TeX documents](corpus/nontex.md),
[additional document types](corpus/variety.md),
[international publications](corpus/global.md),
[government and nonprofit publications](corpus/civic.md), and
[digitized heritage](corpus/heritage.md).

```sh
python -m reflowbench catalog validate corpus/catalog/*.jsonl
python -m reflowbench catalog fetch corpus/catalog/*.jsonl \
  --id sbc-0087-ar-en --out work/candidates
```

To use a candidate in scoring, follow the [local review workflow](docs/annotations.md)
to prepare a checked reference and register the PDF and annotations in a
[corpus manifest](docs/corpus.md). For exploratory scoring against a model
transcription, use the [model-draft pilot workflow](docs/annotations.md#model-draft-pilot-scoring).
The [five-document editorial pilot](docs/five-pilot.md) compares two converters
against frozen, independently model-reviewed references.
The [effective-reference pilot](docs/effective-pilot.md) scores three fresh converters
against both the earlier and corrected five-document references.
The [content-aware results](docs/content-results.md) report matched text fidelity,
coverage, reading order, and separate math and table evidence on the same inputs.
The [25-document pilot](docs/pilot25.md) extends the comparison with
independently model-reviewed references and rendered table and figure results.
The [50-document pilot](docs/pilot50.md) adds a separate extraction-only track
and documents the replay of the alignment scorer on the original 25 PDFs.

Generate [text and structure controls](docs/fixtures.md) to check the scorer,
[layout controls](docs/layouts.md) to test geometry and reading order, and
[glyph challenges](docs/glyphs.md) to test a converter's text recovery.

```sh
python -m reflowbench fixtures --out work/fixtures
python -m reflowbench layouts --out work/layouts
python -m reflowbench glyphs --out work/glyphs
```

The fixture and layout generators include reference and deliberately mutated
EPUBs for paired scoring. The glyph generator provides source PDFs and
reference text for use with a converter.

The visual pilot documents [source crop proposals](docs/visual-sources.md),
[source-only review and freeze](docs/visual-freeze.md), and
[EPUB raster diagnostics](docs/visual-match.md). It covers standalone raster
images for proposed figures and display equations. Approximate matches need
review, and the pilot does not score visual fidelity or equation semantics.

## Project scope

Future work tracks native EPUB conversion, extraction through a shared EPUB
writer, and OCR or model-based extraction separately. The
[methodology](METHODOLOGY.md) describes the measurement and disclosure
protocol. The [roadmap](ROADMAP.md) covers independently verified
annotations, visual and equation evaluation, and broader language and script
coverage, including multiple languages in a single document.

ReflowBench and Vermicell share a maintainer. Independent reruns and review of
references, adapters, and results are welcome. See
[contribution guidelines](CONTRIBUTING.md).

Code and documentation are licensed under [Apache 2.0](LICENSE).
See [NOTICE](NOTICE) for attribution. Corpus items carry their own declared
terms.

See the [ideal EPUB specification](docs/ideal-epub.md) and
[ground-truth architecture and experimental editorial evaluator](docs/ground-truth.md).
The [semantic pilot](docs/semantic-pilot.md) measures notes, headings, navigation,
and reading order on five model-reviewed documents.
The [five-document source recheck](docs/recheck5.md) verifies scoped evidence
and records source-backed reference corrections.
Run the [synthetic editorial controls](docs/editorial-controls.md) to exercise the PDF-bound gate.

Run `reflowbench equations EPUB MATH_EVIDENCE` or
`reflowbench structure-check EPUB STRUCTURE_EVIDENCE` for source-evidence diagnostics.
The [offline paper pilot](docs/check-papers.md) runs both checks on existing EPUBs.
The [inline math diagnostic](docs/inline-math.md) compares supported JATS MathML
against selectable text between prose anchors in the EPUB spine.

The [five-document layer pilot](docs/layers5.md) compares text policies, objects,
semantic structure and browser observations against pinned references and matrix
artifacts. It reports which scopes remain blocked and which outputs were refused.
