# Research PDFs with non-TeX production metadata

The [catalog](catalog/nontex.jsonl) contains 18 PDF candidates across 14 publishers.
It covers publications in English, Japanese, Portuguese, Spanish, and Turkish.
Language tags include substantial abstract prose, including abstracts in
additional languages. Bibliographic entries, affiliations, and titles alone
do not add language tags.

PyMuPDF read the creator and producer fields from the same PDF bytes used to
calculate each catalog checksum. Creator records the application or label
reported by the originating workflow. Producer records the software reported
to have generated the PDF. An em dash indicates an empty field. InDesign
identifies a layout application, while iText, Quartz PDFContext, and Apache FOP identify output
components. These fields describe the delivered PDF. The authors' writing
software is generally unknown. The Apache FOP example has a corresponding
[article publication](https://revistas.javeriana.edu.co/files-articulos/UH/93%282024%29/6592728005/index.html)
in HTML.

| Catalog ID | Subject | PDF creator | PDF producer | Article-level evidence |
| --- | --- | --- | --- | --- |
| `agrmet-2400026` | Agricultural meteorology | `Adobe InDesign 19.5 (Windows)` | `Adobe PDF Library 17.0` | [Licence](https://www.jstage.jst.go.jp/article/agrmet/advpub/0/advpub_D-24-00026/_pdf#page=1) |
| `biodicon-2957435` | Mycology | `Microsoft® Word 2019` | `Microsoft® Word 2019` | [Licence](https://dergipark.org.tr/en/pub/biodicon/issue/82741) |
| `eb-00200` | Information literacy | `Microsoft Word` | — | [Licence](https://www.scielo.br/j/eb/a/Xj7hTQFB4j8QMrT5pBfvMQR/) |
| `elife-94961` | Computational neuroscience | `Adobe InDesign CS6 (Windows)` | `Adobe PDF Library 10.0.1` | [Licence](https://elifesciences.org/articles/94961v1) |
| `elife-96020` | Comparative neuroscience | `Adobe InDesign CC 14.0 (Windows)` | `Adobe PDF Library 15.0` | [Licence](https://elifesciences.org/articles/96020v1) |
| `f1000-bib` | Bibliometrics | — | `iText 4.2.0 by 1T3XT` | [Licence](https://f1000research.com/articles/13-7/v1) |
| `f1000-edu` | Higher education | — | `iText 4.2.0 by 1T3XT` | [Licence](https://f1000research.com/articles/13-22/v2) |
| `f1000-law` | Empirical legal studies | — | `iText 4.2.0 by 1T3XT` | [Licence](https://f1000research.com/articles/12-144/v2) |
| `geousp-238228` | Human geography | `Adobe InDesign 21.2 (Windows)` | `Adobe PDF Library 18.0` | [Licence](https://new.scielo.br/j/geo/a/Hw7KdkhLsRPqs4CnPFhXzZb/?format=pdf&ilang=en&lang=pt#page=1) |
| `hozen-2324` | Conservation ecology | `Adobe InDesign CS5_J (7.0.4)` | `Adobe PDF Library 9.9` | [Licence](https://www.jstage.jst.go.jp/article/hozen/29/2/29_2324/_pdf/-char/ja#page=1) |
| `hssc-01139` | Music and cultural evolution | `Springer` | `iText® 5.3.5 ©2000-2012 1T3XT BVBA (SPRINGER SBM; licensed version)` | [Licence](https://www.nature.com/articles/s41599-022-01139-y) |
| `javeriana-6592728005` | Rural education | — | `Apache FOP Version 2.0` | [Licence](https://revistas.javeriana.edu.co/files-articulos/UH/93%282024%29/6592728005/6592728005.pdf#page=17) |
| `rsp-58-17` | Public health | `Adobe InDesign 19.3 (Windows)` | `Adobe PDF Library 17.0` | [Licence](https://www.scielo.br/j/rsp/a/RYLFqGjRpFk7PJGb7Cfbxrm/?format=pdf&lang=pt#page=1) |
| `sb-5537375` | Environmental sociology | `Microsoft® Word Microsoft 365 için` | `Microsoft® Word Microsoft 365 için` | [Licence](https://dergipark.org.tr/en/download/article-file/5537375#page=1) |
| `specdiv-sd24-11` | Systematic zoology | `Adobe InDesign 17.4 (Windows)` | `Adobe PDF Library 16.0.7` | [Licence](https://www.jstage.jst.go.jp/article/specdiv/29/2/29_SD24-11/_pdf#page=1) |
| `te-3758889` | School architecture | `Microsoft® Word Microsoft 365 için` | `Microsoft® Word Microsoft 365 için` | [Licence](https://dergipark.org.tr/en/download/article-file/3758889#page=1) |
| `uanl-4` | Theatre studies | `Adobe InDesign 21.0 (Macintosh)` | `Adobe PDF Library 18.0` | [Licence](https://dialecticaescenica.uanl.mx/index.php/revista/article/download/4/2/107#page=1) |
| `yyutbd-3895323` | Horticultural science | — | `macOS Sürüm 15.2 (Geliştirme 24C101) Quartz PDFContext` | [Licence](https://dergipark.org.tr/en/pub/yyutbd/issue/88505) |
