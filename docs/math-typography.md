# Which formula differences need review?

The [original comparison](transfer.md) flagged seven newly located Vermicell
expressions. A page review found three visible substitutions, three differences
in typeface and one readable ellipsis. The [new diagnostic](math-typography.json)
separates those same four typography cases from the three character errors.

This is development evidence. The page review prompted the rule change.
The original 435 strict verdicts are retained.

| Earlier sample, 145 formulas per tool | Strict match | Typography variant | Other difference | Unknown |
| --- | ---: | ---: | ---: | ---: |
| Calibre | 20 | 2 | 102 | 21 |
| PyMuPDF with shared writer | 9 | 0 | 63 | 73 |
| Vermicell | 91 | 19 | 34 | 1 |

The second column of counts identifies possible alternative representations.
These cases receive no automatic upgrade to a strict pass. The check considers
explicit typeface markup, italic variation in indexed notation and different
spellings of an ellipsis. It preserves distinctions such as script attachment,
operator order, bold mathematical alphabets and conflicting uses of the same
letter within a formula. It cannot establish general mathematical equivalence.

For instance, in the Elsevier article, replacing decimal points with colons is
still a content difference. In the Springer article, three spaced dots in a list
are a typography variant. The [controls](../tests/test_math_meaning.py) also
exercise changed operators, missing signs, moved and transposed indices and
lookalike characters. They use a fixed random seed, three prose languages
and three markup or paragraph layouts.

To repeat the comparison with the [archived inputs](transfer.md#replay), run

```sh
python -m scripts.math_transfer --root "$root" score --runs "$root/runs" \
  --meaning-diagnostics --out "$root/math-typography.json"
```

The report records code checksums. For later revisions, compare formula IDs
and verdicts separately from the checksums.
