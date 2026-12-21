# Fresh conversion of the five semantic-pilot PDFs

The same five original PDF byte streams were passed to Calibre 9.18.0, Vermicell at `1053a244948a3a5af084d8589339e5b2d35a9ddd`, and PyMuPDF 2.3. Each of the 15 invocations ran fresh in December 2026. The five source SHA-256 hashes matched the 50-document matrix before and after conversion and agreed with all corresponding historical ledger entries.

| Tool | Attempts | EPUBs | Refusals | Byte-identical EPUBs | Identical EPUB reader results |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibre | 5 | 5 | 0 | 0 | 5 |
| Vermicell | 5 | 4 | 1 | 4 | 4 |
| PyMuPDF | 5 | 5 | 0 | 5 | 5 |

Each returned EPUB was opened and verified against its fresh ledger and matrix digest. The comparison checked the paths and bytes of every uncompressed ZIP file member. Across the five Calibre pairs, changes were confined to `content.opf` and `toc.ncx`. The observed changes included generation timestamps, generated identifiers, and identifier assignments and ordering in package metadata. All five pairs gave identical results from the benchmark EPUB reader. Every uncompressed member matched for all returned Vermicell and PyMuPDF EPUBs.

Vermicell again refused `sbc-0087-ar-en` with exit code 2 and the native code `slides`. Its refusal declaration and log matched the historical run. The report hash differed in its timing and peak memory fields.

[fresh5.json](fresh5.json) records the matrix and ledger hashes, per-document input and output hashes, and comparisons with the published [matrix50.json](matrix50.json). The run directory holds the matrix with fresh artifact pins, per-tool JSONL ledgers, raw converter logs, EPUBs, and native reports. The matrix carries the original freeze and source pins and the fresh artifacts and ledger hashes.

## Reproduce

Use Python 3.12 with the project dependencies and PyMuPDF 2.3, Calibre 9.18.0, and Node 26.4.0 with the Vermicell checkout above and its lockfile dependencies installed. The runner uses the default PDF-to-EPUB flags in Calibre and the prior run's Calibre configuration. Vermicell uses the source CLI with its default PDF.js extractor and 256 MiB cache. PyMuPDF uses the default page text extraction and the EPUB writer in `scripts/local_tools.py`. The writer SHA-256 is `410aa669835138f30a0db2c52e3c4798e8d8aabe27740a732394bcc64959e6c3`. Each conversion has a 240-second timeout.

From the repository root, set the variables below to the local input and tool locations. `FIVE_IDS` is a newline-delimited list of the five document IDs in pilot order. Name the corresponding original inputs `ID.pdf` under `PDF_DIR`. Set `FRESH_DIR` to a new or empty directory. Point `TMPDIR` and `CALIBRE_TEMP_DIR` to writable scratch space and `CALIBRE_CONFIG_DIRECTORY` to the prior run's Calibre configuration.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m scripts.fresh_run \
  --ids "$FIVE_IDS" --pdfs "$PDF_DIR" --baseline docs/matrix50.json \
  --output "$FRESH_DIR" --calibre "$CALIBRE_CONVERT" \
  --vermicell-repo "$VERMICELL_REPO"
```

The pilot order is `civic-wmde-cc-guide`, `hal-licenses-slides-fr`, `civic-qld-banana`, `plos-one-0337884`, `sbc-0087-ar-en`. Use the new run's hashes to bind its artifacts. Calibre package metadata and runtime measurements can change across runs.
