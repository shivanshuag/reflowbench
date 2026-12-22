# Methodology

ReflowBench v0.1 compares selectable text and selected structural features
in two sets of reflowable EPUBs made from the same source documents.
Synthetic cases with independent references exercise scoring and the report
pipeline. Results describe the tested corpus, references, and tool versions.

## Reference and outcomes

Use the same versioned corpus for both sides. Keep the source PDF, its digest,
provenance, licence, UTF-8 transcription, and any structural annotations.
An independent reference comes from the authored source or a checked
transcription. If PDF-extracted text is used for an exploratory comparison,
record the extractor and version and label the result as agreement with that
extractor. See the [corpus registry](docs/corpus.md).
The [ideal EPUB specification](docs/ideal-epub.md) defines the draft editorial target.

Record one outcome per source for each run. Explicit refusals contribute
empty output to the all-document scores. The paired subset requires EPUBs
from both sides and a nonblank reference. Report both subsets with their
document counts so readers can see whether changes in coverage affect the
result. Runner failures and timeouts require investigation before pairing.

## Text and structure

The primary character error rate divides the sum of Unicode code point
edits by the sum of reference code points after whitespace collapse.
Literal and reflow-normalized rates expose sensitivity to line breaks,
hyphenation, and NFC. Bounded alignments are flagged for review. Inspect
document-level changes and structural diagnostics alongside the aggregate.
The structural measures depend on the annotations supplied for each case.
See the [metric definitions](docs/metrics.md).

Report language, script, reading direction, document type, tier, and
multilingual status with their denominators. Tag each language and script
present in a document, including languages that occur within the same
document. Language and script groups can overlap. Direction and reading
order capture different properties, and visually correct bidirectional
rendering still requires a visual check.

## Planned evaluation tracks

- **Native EPUB** evaluates the EPUB that each converter produces through
  its ordinary workflow.
- **Shared writer** evaluates extraction and layout by passing compatible
  intermediate representations through a versioned EPUB writer with fixed
  settings. Record any adapter transformations.
- **OCR and model** evaluates text recovery from page images, including
  scans and multilingual layouts. Record input rendering, model versions,
  prompts where applicable, settings, and the output path to EPUB.

Publish each track separately with its protocol, coverage, and reproducible
inputs. The initial scorer takes native EPUB files, and the synthetic smoke
test uses independently generated reference EPUBs.

## Reproduction and review

Record the corpus version, source hashes, tool versions, invocation, and
configuration. Retain the paired manifest, coverage and refusal counts,
and scoring reports. Publish only artefacts and logs cleared for
redistribution. The ReflowBench and Vermicell projects share a maintainer.
Disclose maintainer involvement and any converter-specific configuration
when presenting results. Independent reruns and review of references,
adapters, and findings are encouraged.

## Testing whether a scoring rule generalizes

Separate the **scorer** from the **experiment**. A scorer uses source obligations
and observed EPUB evidence. A replay script can check specific identifiers,
hashes, versions and sample sizes to reproduce an experiment. A regression
fixture may name a document to reproduce a failure. A name, converter,
publisher, known answer or file path must never select a scoring rule.

Before evaluating a new set, record the scoring revision, source selection
rule, candidates, exclusions and exact input hashes. Choose from the source
files before inspecting converter outputs. Verify that the documents do not
overlap development inputs. Keep all outcomes, including refusals, unknowns
and zero changes. Report the number of newly assessable cases separately
from how many pass. A gain in coverage alone cannot establish correctness.

Test harmless variations and intentional damage in pairs. Change identifiers,
prose and notation independently. Duplicate a candidate location to check
that the matcher abstains when evidence is ambiguous. Check the original
scores by occurrence and retain public before-and-after evidence.

If inspecting an evaluation reveals a bug, keep the first result. Label any
revised run on those files as development evidence. Use another untouched
sample for a new transfer claim. Record source-specific editorial decisions
as explicit annotations with provenance and keep their results separate
from automatic scores.
