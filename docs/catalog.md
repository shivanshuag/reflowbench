# Public PDF candidate catalogs

The JSON Lines files in `corpus/catalog/` record public source PDFs and licence evidence. The rows represent candidates for curation. Scoring uses annotated corpus manifests and verified references as described in the [corpus guide](corpus.md).

## Validate and summarize

```sh
reflowbench catalog validate corpus/catalog/*.jsonl
```

Validation runs offline. It checks the row format and rejects duplicate IDs, checksums, and download URLs across all supplied files. The JSON summary counts candidates by language tag, primary language subtag, script, direction, document type, licence, publisher, and feature. It reports the same breakdown for all candidates, the `multilingual` subset, and the `single_language` subset. Each candidate contributes at most once per primary language subtag, so a document tagged `pt-BR` and `pt-PT` counts once under `pt` in `primary_languages`.

Each row has the following fields.

| Field | Value |
| --- | --- |
| `id` | Stable lowercase ASCII ID using letters, digits, and single hyphens |
| `url` | HTTPS endpoint that serves the PDF |
| `sha256` | SHA-256 checksum of the PDF, in lowercase hexadecimal |
| `title`, `publisher`, `type` | Document title, publishing organization, and document type |
| `languages`, `scripts` | Nonempty lists of language tags and ISO 15924 script codes |
| `direction` | `ltr`, `rtl`, or `mixed` |
| `multilingual` | Boolean indicating more than one primary language subtag |
| `licence` | Redistribution licence recognized by the corpus registry |
| `provenance` | HTTPS page documenting the source's licence |
| `features` | List of observed document features |

Verify the licence against the linked evidence when adding a row. Offline validation checks that the licence identifier and evidence URL are present and well formed.

## Fetch PDFs

```sh
reflowbench catalog fetch corpus/catalog/*.jsonl --out work/catalog
```

Use repeatable `--id` options to fetch a subset. PDFs are written to `work/catalog/pdfs/<id>.pdf` after verification. A matching existing file is reused. Checksum mismatches produce an error and leave existing files in place.

Fetch uses HTTPS with certificate verification and public IP addresses and follows up to five redirects per PDF. It checks the PDF header and SHA-256 checksum before publishing each file. Set `--max-bytes` to change the per-file limit of 128 MiB or `--timeout` to change the per-file network timeout budget of 60 seconds. DNS resolution uses the system resolver.
