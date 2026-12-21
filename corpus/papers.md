# Research paper candidates

The [paper catalog](catalog/papers.jsonl) contains 50 publisher-hosted research
PDF candidates. The selection favors dense mathematical notation, grouped table
headers, and pages where figures and captions complicate reading order.
Language and script describe the English body prose in Latin script. Symbols
used in formulas and languages appearing only in citations or names are
outside this classification.

| Journal | Publisher | Candidates | Article-level evidence |
| --- | --- | ---: | --- |
| Algebraic Combinatorics | The Combinatorics Consortium | 23 | Article page and notice on the PDF cover |
| Electronic Journal of Differential Equations | Texas State University | 19 | Notice on the PDF's first page |
| PLOS One | Public Library of Science | 8 | Article page, PDF copyright statement, and Crossref version-of-record licence deposit |

Every cataloged URL returned a parseable PDF. The SHA-256 is for the
downloaded PDF bytes, and each entry's provenance points to its own licence
evidence. All 50 papers carry CC BY 4.0. The journal policies describe the
licensing arrangements. [Algebraic Combinatorics](https://alco.centre-mersenne.org/page/copyright-notice/),
[Electronic Journal of Differential Equations](https://ejde.math.txstate.edu/i2authors.html),
[PLOS One](https://journals.plos.org/plosone/s/licenses-and-copyright).

The `display-math` tag indicates at least three automatically identified
numbered displays, based on the position of equation numbers beside
mathematical text. The `dense-display-math` tag indicates at least 20 by
the same heuristic. These thresholds guided selection and are approximate
because PDF text runs can split or merge parts of a formula. Table and
figure captions guided additional screening. The examples below were also
checked on rendered pages.

| Candidate and PDF page | Reflow challenge |
| --- | --- |
| `alco-432`, p. 20 | Six numbered displays (96–101) on one page, with stacked binomial coefficients, products with limits, and a piecewise expression. |
| `alco-427`, p. 28 | Figures 12–14 alternate with body paragraphs. The three figures contain 6, 12, and 6 vector diagrams respectively, for 24 diagrams on one page. |
| `alco-418`, p. 11 | Figures 5 and 6 each place two graph diagrams side by side above a shared caption and are followed by a proof. |
| `plos-one-0346080`, p. 36 | Figure 9 occupies the upper part of the page, above the two panels of Figure 10. PDF text extraction returns Figure 10's caption before Figure 9's, reversing their visible order. |
| `plos-one-0354246`, p. 20 | Table 4 spans 540 of 612 PDF points (88% of page width). It contains seven columns and four header rows, with two node-type groups nested inside one numerical method group. |
| `plos-one-0347322`, p. 21 | Table 1 spans 540 of 612 PDF points. It uses six columns with nested column labels for the two numerical methods and shares a page with Figure 6. |
| `plos-one-0321154`, p. 13 | Table 9 spans method groups across adjacent function columns. A second table follows immediately before the next section. |
| `plos-one-0318157`, p. 12 | Table 1 spans about 423 of 612 PDF points and has ten columns. Fractions, powers, and transformed expressions repeat across dense table cells. |

The table hierarchy examples use nested column headers. A table embedded in
another table's cell remains an unverified case. The catalog records item-level
article licences. A separate rights review would be needed before redistributing
any separately credited content. The catalog stores metadata only. Benchmark
scoring additionally requires an independently reviewed reference and, where
applicable, structure annotations for the features under test.
