# Production scorer challenges on freshly converted EPUBs

The three fresh EPUBs for the German Creative Commons guide each passed an EPUB repack and a one-character deletion challenge. The Vermicell EPUB also passed a broken note link challenge. All challenges use the pinned effective reference for the same input PDF and score the edited editions with the functions used by the effective pilot.

| Tool | Scores preserved after repack | Aligned edits before → after deletion | Matched reference characters |
| --- | --- | ---: | ---: |
| Calibre | All | 55 → 56 | 32,012 |
| Vermicell | All | 173 → 174 | 31,654 |
| PyMuPDF | All | 1 → 2 | 32,012 |

Repacking reordered ZIP members and recompressed the existing payloads, with the uncompressed MIME member first. For the deletion, each tool's baseline alignment supplied an exact, unique reference passage. The edit removed one interior character from the XHTML for that passage, and the reader confirmed exactly one character had disappeared from normalized spine text. Matched units and matched reference characters stayed constant, so the extra edit increased aligned character error rate in every case.

The note challenge selected an existing typed reference with both a working forward link and backlink. Changing only its forward target to a nonexistent fragment took the internal typed round-trip score from 7/7 to 6/7 while preserving the content scores. This tests navigation inside the EPUB. The German effective reference yielded zero matches for source-grounded forward links for that edition, so the challenge uses the independently measured internal round-trip result.

The scoring call uses empty external visual and math evidence mappings for every edition in this challenge. Its repack comparison therefore covers the production score fields as computed with those mappings. The sensitivity checks concern text and note navigation.

[The challenge results](fresh-challenges.json) record the artifact hashes and observed metrics. From the repository root, replay against local sealed inputs and fresh artifacts using the matrix digest recorded there:

```sh
python -m scripts.fresh_challenges \
  --matrix-sha256 "$FRESH_MATRIX_SHA256" --out "$RESULT_JSON"
```

The command fails before writing results if an input pin differs, a required positive case is absent, or a challenged metric fails its check. Edited EPUBs are temporary and their original editions are rechecked after scoring.
