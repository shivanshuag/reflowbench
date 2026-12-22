# Reading pilot on five PDFs

The pilot measures four properties of the EPUBs from the same five source PDFs and three converters in the [fresh conversion run](fresh5.md). The [results JSON](reading5.json) records each document, converter outcome, and denominator. Vermicell misclassified the Arabic–English illustrated storybook as slides and declined it. Comparisons across all three converters therefore use the four documents for which all returned an EPUB. The two returned storybook EPUBs are reported individually.

- **Complete selectable text** checks that each eligible passage is recoverable in the XHTML spine, using licensed normalization and a distinct span for each occurrence. An unambiguous changed passage can fail. Missing, substituted, and ambiguous material can remain unknown. Layout, captions for images, math fidelity, and the order between passages need separate checks. [Text scoring](reading-text.md)
- **Prose flow** checks paragraph and lead boundaries and the partial order required by the source graph. It can detect a printed line turned into a new paragraph, two paragraphs run together, or a reversed required pair. Natural line wrapping, source-supported breaks, and reordering of independent units are allowed. The probe uses DOM order and leaves insufficiently matched units unknown. [Flow scoring](reading-flow.md)
- **Screen fit** checks geometry in Chromium at 360 and 800 CSS px with 100% and 200% text scale. A configuration passes when the scale applies as requested and the probe finds no chapter-wide horizontal overflow, out-of-viewport content, clipping, or broken images. Local scrolling is allowed. This says little about label size, content fidelity, or behavior in other reading engines. [Rendering probe](render-probe.md)
- **Reader checks** use 18 model-reviewed tasks selected after inspecting the conversions. Each task applies the same expected result to the available outputs. The tasks include reading a formula, looking up a value in a table, identifying curves, and following a figure or note reference. This targeted sample does not estimate document-wide accessibility or reading success.

## Common four documents

Each cell shows passed / failed / unknown. The columns measure different properties and use different denominators.

| Tool | Selectable text (289) | Prose flow (149) | Screen fit (16) | Reader checks (16) |
| --- | ---: | ---: | ---: | ---: |
| Calibre | 183 / 18 / 88 | 73 / 33 / 43 | 9 / 7 / 0 | 6 / 10 / 0 |
| PyMuPDF | 233 / 4 / 52 | 19 / 122 / 8 | 13 / 3 / 0 | 4 / 12 / 0 |
| Vermicell | 202 / 18 / 69 | 107 / 1 / 41 | 13 / 3 / 0 | 9 / 7 / 0 |

In the PLOS paper, character error previously penalized Vermicell for the lack of selectable notation in visually preserved equation images and for relocated front matter. The separate checks show 43 of 55 prose units passing flow and five of nine reader tasks passing. Vermicell’s image of equation (19) preserves the visual summation bounds, while its text alternative conflates them. Its labeled rendering of Table 1 supports the sampled coefficient lookup. The Figure 1 link lands on the table caption. Calibre and PyMuPDF each passed two of the nine tasks. The older character-error result retains its original interpretation. [Character error audit](cer-audit.md)

On the Wikimedia Deutschland licensing guide, PyMuPDF retains 109 of 110 complete selectable passages. Only five of 78 prose units pass flow, because extracted print lines repeatedly become separate paragraphs. Vermicell passes flow on 58 units and the probe detects one involuntary split. Two visually distinct source boundaries had been folded into prose units by the text reference. The flow check licenses those two exact positions for every converter. In controls on the PLOS EPUB, an inserted hard break added one flow failure. Merging two adjacent prose units into one paragraph added two. A whitespace-only line ending left flow unchanged. Selectable-text counts stayed unchanged in all three controls.

For future sets, author and freeze tasks from the source before viewing converter outputs. Apply the same pass criteria to every output, allow equivalent representations that satisfy the task, and blind reviewers to converter identity where feasible.

## Replay

With the pinned review package available, run the [replay CLI](../scripts/reading_pilot.py) from the repository root. Set `READER_LOCK` to the provided reader lock and `READING_REPORT` to a local output path.

```sh
python -m scripts.reading_pilot replay \
  --lock "$READER_LOCK" \
  --lock-sha256 bba183b4a68921d7012a4cb85c5d75a5af9d43d337bd8f25246e1e35d6022ede \
  --output "$READING_REPORT"
```

The replay validates the lock and its inputs, recomputes the automated text and flow checks, and reads the sealed task observations and pinned screen measurements.

The [five-document placement review](placement5.md) adds optional, source-bound alternatives and checks for missing content and incorrect order.
