# Paired mathematical quality

```sh
python -m reflowbench math-quality SOURCE.xml BASELINE.epub CANDIDATE.epub   --reviews REVIEWS.json > report.json
```

The review file is optional. Each EPUB is compared independently against every
`inline-formula` and `disp-formula` in the same JATS body. The report gives
each formula a one-based document-order ordinal, JATS ID, and source path.
Enclosing tables, figures, and formula groups appear on the formula row.
Each formula contributes once to the overall totals, including formulas
inside other obligations. The role totals give the inline and display
denominators separately.

| Axis | Evidence used |
| --- | --- |
| `coverage` | A uniquely located gap retains the complete bounded source glyph sequence, the same MathML tree, or an equivalently complete representation attested by review. |
| `visual` | Review of the rendered formula against the reference edition, including its visible glyphs, marks, arrangement, and legibility. |
| `meaning` | Review of the source and observed formula, including changes to the operands, operators, order, scope, or grouping. |
| `structure` | Exact MathML tree equality, matching glyphs and supported script roles, or reviewer evidence for the formula's structural layout and attachment. |
| `selectable_text` | Exact ordered source glyph fidelity in bounded DOM text, or evidence of an exact copy from the reader. The DOM check is a proxy for selectable text. Script roles are scored under structure. |

`dom_text_present` distinguishes a nonempty located text gap from the
selectable glyph fidelity result. A wrong glyph can fail fidelity while the
gap still contains text. Reader selection behavior and CSS require review.
A located image-only formula fails selectable text even if it has good alt
text and earns full credit on the other four axes. Native MathML has its own
representation count and its selectability requires copy evidence. Visual
and meaning are left unresolved by markup and text comparisons.

Automatic location requires unique adjacent prose on both sides in the same
linear EPUB spine block. Equations in display blocks, tables, and other
contexts outside this matcher remain in the denominator and can be resolved
through review. A whitespace-only gap supplies evidence about DOM text only.
Unsupported source structures, ambiguous anchors, and opaque images and
native math remain visible in the report. The bounded glyph matcher preserves
sign distinctions and does not equate a stacked fraction with a slash. It
recognizes supported Unicode script glyphs and explicit HTML script tags.
Review can resolve complex formulas. Each axis reports pass, fail, and
unresolved outcomes, and the paired table counts how each formula moves
between outcomes. Interpret unresolved outcomes independently of failures.
The report has no composite score.

## Formula reviews

Pin a record to the source SHA-256, one EPUB SHA-256, and the source formula's
ordinal from the unreviewed report. Use one record per pinned formula and
edition. Include only axes considered in the review. In the evidence field
identify the EPUB spine location, the source reference, and the observations
that support each judgment. For a selectable text review, record what was
copied and how it compares with the source formula. A review can name the
representation where prose anchoring could not locate it.

```json
{
  "version": 1,
  "reviews": [
    {
      "jats_sha256": "1234567890123456789012345678901234567890123456789012345678901234",
      "epub_sha256": "0123456789012345678901234567890123456789012345678901234567890123",
      "ordinal": 11,
      "representation": "image",
      "axes": {
        "coverage": true,
        "visual": true,
        "meaning": true,
        "structure": true
      },
      "evidence": "Reference p. 4, equation 3, and chapter.xhtml#eq3 show the complete square root of x + 1. The image is legible, and the radical bar spans the full sum in both renderings."
    }
  ]
}
```

Representation values are `image`, `native_math`, `text`, `mixed`,
`other`, and `absent`. Invalid fields, duplicate records, stale pins, and
credit conflicting with the representation cause the command to fail. The
report retains each applied review with its evidence.
