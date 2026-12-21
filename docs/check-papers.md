# Offline paper checks

The paper pilot runs equation and structure diagnostics over EPUBs paired with
unreviewed JATS evidence. It validates IDs against the pilot manifest, checks
available source and EPUB pins, and records digests of the input files. Matching
evidence sets may cover a subset of the manifest. Legacy structure evidence
contains no embedded article ID or JATS digest. Supply the pinned local XML to
regenerate and check both evidence files directly.

```sh
PYTHONPATH=. python scripts/check_papers.py \
  --math-dir "$MATH" --structure-dir "$STRUCTURE" --jats-dir "$JATS" \
  --epub-dir "$FIRST_OUTPUTS" --epub-dir "$SECOND_OUTPUTS" --out "$LOCAL_REPORT"
```

Each EPUB directory may include an existing `run.jsonl` with source and output
pins. The report distinguishes diagnosed EPUBs, missing EPUBs, refusals and
failed outputs. It keeps each evaluator’s findings independently and requires
a fresh report directory. The output is provisional and local. Ambiguous
equations, images, affiliations between source elements and EPUB elements,
and visual rendering may require direct review.

See the [equation checks](equations.md), [structure checks](structure-check.md)
and [editorial inclusion and exclusion pilot](editorial-pilot.md) for the
individual checks and their coverage.
