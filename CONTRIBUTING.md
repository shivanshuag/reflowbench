# Contributing

Use Python 3.12 or newer. From a checkout, install the package and run the
tests.

```sh
python -m pip install -e .
python -m unittest discover -s tests
```

Install the fixture extra with `python -m pip install -e '.[fixtures]'` when
working on the [synthetic fixtures](docs/fixtures.md). Run the README
quickstart for changes to fixture generation, pairing, or scoring.

For corpus contributions, include the source provenance, redistribution terms
for the precise artefacts, the PDF digest, an independently prepared reference,
and the language, script, and direction metadata. Document how annotations were
prepared and reviewed. For page-image transcriptions, include the page source
and the independent verification record. Use original or redistributable
material and exclude personal or confidential data. See the [corpus format](docs/corpus.md).

For results or discrepancy reports, include the corpus revision, software
versions, settings, commands, and a redistributable reproduction where
available. Declare any relationship to the converters being evaluated.
Independent reproduction and corrections to references or scoring are
welcome. Contributions to benchmark code and documentation use the
repository's [Apache 2.0 licence](LICENSE). Preserve the applicable terms
and attribution for contributed corpus material.
