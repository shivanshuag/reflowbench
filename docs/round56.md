# Round 56 · New editions for a transfer check

The [selection](round56-selection.json) contains **25 PDFs with 1,611 pages
across ten languages**. Each PDF has a publisher-linked HTML or article XML
companion. The [reference lock](round56-lock.json) records the hashes, eligible
content, exclusions within documents and converter versions. This is a
purposeful challenge set. The passages are unevenly distributed across books
and papers, so pooled scores will favor long works.

| Source group | PDFs | Pages | Prose passages | Inline formulas |
| --- | ---: | ---: | ---: | ---: |
| Illustrated stories | 8 | 99 | 136 | 0 |
| Research papers | 13 | 252 | 320 | 370 |
| Full books | 4 | 1,260 | 2,802 | 0 |

The 240 source tables and 80 article figures are inventory counts. PDF
support and comparison coverage must be checked separately. Images outside
figure tags, including story illustrations, are absent from those counts.
The publisher fields contain 19 labels, including related imprints and
regional editions.

## What makes the sample difficult?

- Six papers emphasize inline mathematics. Four have candidate two-column
  pages based on vertically overlapping text blocks. The source group includes
  stochastic models, signal estimation, physics and social learning.
- Seven papers emphasize wide or similar tables. The largest source grid
  has 22 columns. Four tables in the medical physics article have 21 columns.
  The screen found nine neighboring pairs with similar headers. These can
  expose incorrect matches even when two tables look nearly identical.
- Seven bilingual stories pair English with Arabic, Hindi, Bengali, Cantonese,
  Ukrainian, Amharic or Dinka. A monolingual Plains Cree edition uses Canadian
  Aboriginal syllabics. For Arabic and Bengali, the reference uses the
  publisher translation on the page aligned by its English companion. The
  PDF text layer alone did not verify those passages. Only six of eleven
  Hindi passages met the direct text check.
- The books cover an anatomy lab, engineering statistics in French, a
  language course and poetry. All four use Pressbooks. The source XML and
  HTML methods do not independently verify poetry line breaks or math
  embedded as images in books.

## Selection before conversion

We used the [predeclared sampling procedure](reassessment-protocol.md#round-56--test-on-unused-editions)
and pinned the scoring code at `f5542e7`. The article screens used disjoint
even and odd PMC identifiers for math and tables. We checked versioned
article packages against the DOI in the PDF and compared their file hashes.
For stories the publisher page must link the exact PDF. For books we checked
the repository record and uniquely matched full HTML paragraphs in PDF order.

We screened identifiers, URL variants, DOI, titles and PDF digests against
the previous catalogs, study records and local source archives, including
638 distinct prior PDF paths. No match was found for the chosen editions.
This does not prove novelty outside the inventories inspected. We excluded
the previous story collection at work level. Metadata searches were broader
than full candidate checks. The [screening log](round56-screen.json) lists
candidate-level exclusions and nine additional source-verified reserves.
Reserve editions are now source-screened. They must be disclosed as such
in any subsequent use.

To fit the 25-document design, we kept every table candidate from the final
seven, preferred different publishing workflows for the six math slots and
kept Cantonese for the Han-script slot. Book selection favored distinct
subject matter, table layouts, extended prose and verse. The standards for
PDF evidence were fixed before reviewing converter outputs. No converter
verdict was used to select an edition.

## Sources and counts

| Publisher record | Languages | Pages | Prose | Math |
| --- | --- | ---: | ---: | ---: |
| [الذهاب إلى النرويج](https://lidastories.net/uk/stories/ar/0029/) | ar, en | 10 | 16 | 0 |
| [सोने जाना](https://lidastories.net/canada/stories/hi/0007/) | hi, en | 13 | 17 | 0 |
| [পরিবার সম্পর্কে কথাবার্তা](https://lidastories.net/canada/stories/bn/0025/) | bn, en | 11 | 18 | 0 |
| [我屋企人](https://lidastories.net/canada/stories/yue/0019/) | yue, en | 9 | 14 | 0 |
| [Їжа](https://lidastories.net/uk/stories/uk/0018/) | uk, en | 9 | 14 | 0 |
| [ልብስ መግዛት](https://lidastories.net/canada/stories/am/0021/) | am, en | 9 | 14 | 0 |
| [Anyiköl Malik](https://lidastories.net/uk/stories/din/0014/) | din, en | 11 | 18 | 0 |
| [ᐊᐢᑭᐤ ᒣᐢᑯᒋᐸᔪᐏᓇ](https://indigenousstorybooks.ca/stories/crk/0004/) | crk | 27 | 25 | 0 |
| [A new Landslide Investigation and Simulation Archive through downscaled landslide experiments](https://pmc.ncbi.nlm.nih.gov/articles/PMC12540751/) | en | 15 | 33 | 0 |
| [Hybridizing deep learning algorithms and geostatistical approaches for improved crop yield disaggregation](https://pmc.ncbi.nlm.nih.gov/articles/PMC12965609/) | en | 30 | 96 | 1 |
| [Diversity, ecology and distribution of benthic diatoms in thermo-mineral springs in Auvergne (France) and Sardinia (Italy)](https://pmc.ncbi.nlm.nih.gov/articles/PMC6637927/) | en | 27 | 29 | 0 |
| [Simulating soil salinity dynamics, cotton yield and evapotranspiration under drip irrigation by ensemble machine learning](https://pmc.ncbi.nlm.nih.gov/articles/PMC10282761/) | en | 15 | 15 | 0 |
| [Energy security for socio-economic and environmental sustainability in Pakistan](https://pmc.ncbi.nlm.nih.gov/articles/PMC6197421/) | en | 21 | 21 | 0 |
| [Impact of Voxel Grid Size and Statistical Uncertainty on Surface Depth Dose Via Various Planning Techniques and Immobilization Devices Using Monte Carlo Algorithm](https://pmc.ncbi.nlm.nih.gov/articles/PMC13010009/) | en | 13 | 8 | 0 |
| [Postpancreatectomy diarrhoea: prospective, single-centre longitudinal analysis of incidence, risk factors, management, and impact on quality of life.](https://pmc.ncbi.nlm.nih.gov/articles/PMC13010069/) | en | 11 | 21 | 0 |
| [Measuring electric-acoustic heterodyning in piezoelectric materials](https://pmc.ncbi.nlm.nih.gov/articles/PMC12823382/) | en | 6 | 4 | 41 |
| [Symmetry breaking and avalanche shapes in modular neural networks](https://pmc.ncbi.nlm.nih.gov/articles/PMC12894368/) | en | 13 | 20 | 33 |
| [Stochastic Reaction Networks Within Interacting Compartments with Content-Dependent Fragmentation](https://pmc.ncbi.nlm.nih.gov/articles/PMC13243320/) | en | 34 | 14 | 102 |
| [Solving the cooling flow problem with combined jet-wind AGN feedback](https://pmc.ncbi.nlm.nih.gov/articles/PMC13330858/) | en | 11 | 27 | 65 |
| [Extended Kalman Filters, Least Squares Methods, and Successive Linear Estimator for Inverse Problems in Groundwater Flow](https://pmc.ncbi.nlm.nih.gov/articles/PMC13703052/) | en | 34 | 21 | 81 |
| [Social learning undermines performance and increases inequality when decision outcomes depend on prior success](https://pmc.ncbi.nlm.nih.gov/articles/PMC13873406/) | en | 22 | 11 | 47 |
| [Human Anatomy Lab Manual](https://openlibrary-repo.ecampusontario.ca/jspui/handle/123456789/576) | en | 240 | 178 | 0 |
| [Introduction aux méthodes statistiques en ingénierie](https://openlibrary-repo.ecampusontario.ca/jspui/handle/123456789/2185) | fr | 662 | 1378 | 0 |
| [Introduction to French (2nd ed.)](https://openlibrary-repo.ecampusontario.ca/jspui/handle/123456789/1604) | en, fr | 211 | 187 | 0 |
| [Naming the Unnameable : An Approach to Poetry for New Generations](https://openlibrary-repo.ecampusontario.ca/jspui/handle/123456789/510) | en | 147 | 1059 | 0 |

## Rebuild the references

Use the [pinned environment](prospective20.md#reproduce-the-experiment) from
the repository root with a fresh absolute output directory in `ROOT`. The
original files stay with the publishers. The manifest records the links
and license for each edition. Some licenses have noncommercial and
share-alike conditions. A changed upstream file will fail hash verification.

```sh
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
python -m scripts.fresh25_sources --selection docs/round56-selection.json \
  --root "$ROOT/sources" --fetch
python -m scripts.fresh25 --selection docs/round56-selection.json \
  --root "$ROOT/sources" freeze --out "$ROOT/lock.json"
cmp docs/round56-lock.json "$ROOT/lock.json"
```

The lock includes the legacy runner's default audit settings. For this
experiment use the round 56 sample, including unchanged verdicts and structure
abstentions, instead of the default sample.
