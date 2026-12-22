# Vermicell findings

These findings cover the 25-PDF ReflowBench pilot and an earlier eight-paper inline math comparison at Vermicell revision `1053a24`. The pilot includes the first five reviewed PDFs. [Pilot methods and results](pilot25.md) · [Per-object assessments](objects25.json) Page numbers below are one-based PDF page indices. Critical means conversion was refused for an in-scope document. High means content, meaning, reading sequence, or navigation is materially affected. Medium means structure, accessibility, or glyph fidelity is affected.

Fetch each exact PDF by candidate ID with `python -m reflowbench catalog fetch corpus/catalog/*.jsonl --id ID --out work/candidates`. The catalog supplies the source checksum. Convert the PDF at the recorded revision with standard settings and keep the report. Compare PDF pages with EPUB spine XHTML in OPF order, the navigation document, and packaged image assets. For equation layout, render the EPUB with its packaged styles in a browser with network access disabled. [Catalog and download instructions](catalog.md)

## First five PDFs

| ID | Severity | Source and locator | Expected and observed | Regression check |
| --- | --- | --- | --- | --- |
| VM-001 | Critical | Six [Storybooks Canada bilingual editions](../corpus/books.md) listed below, cover through credits | Vermicell refused all six illustrated books as slides (W-93) and returned no EPUB. | Require a returned EPUB for each book. Check the full cover-to-credits sequence, scene-to-passage association, bilingual block order, language and direction markup, combining marks, and credits and licence links for each edition. |
| VM-002 | High | [`civic-qld-banana`](../corpus/civic.md), p. 1, title, abstract and case studies | The title and abstract lead into three complete case studies, each read down its own column. The EPUB interleaves pieces of the title and abstract in the first chapter's table lead. The three studies become a row-wise comparison, and the Tully row assigns the annual benefit value to capital cost and attaches annual units to the capital amount. The case 2 fallow and crop phrase is interrupted by other studies. | Check full title and abstract order, then the contiguous location, practices, cost, annual per-hectare benefit, and payback for each case. Verify the capital amount and annual per-hectare benefit on the rendered Tully row. |
| VM-003 | High | [`civic-qld-banana`](../corpus/civic.md), p. 1, the six case charts and photographs | Each case has a cost bar chart and a yield curve. The first cost chart appears as a partial crop after the Case 3 summary, with its outer ticks detached. The other five plots have no associated body image or accessible equivalent. Axis values and bar labels become headings and navigation entries. The five lower photos appear away from their cases, with repeated crops and empty alternative text. The three header photos survive in the cover facsimile. | Check that all six plots preserve marks, units, scale and case association. Exclude axis values from headings and keep the photos and their captions with their respective case. |
| VM-004 | High | [`civic-qld-intensive`](../corpus/civic.md), p. 1, support counts, savings, benefit ratio and outcomes | The source associates 134 with young people and 456 with family members. The EPUB runs the counts together and interleaves their descriptors. A raster repeats most support, cost and benefit content that is subsequently reflowed. The cost and subgroup numerals are promoted to chapter headings. The severity footnote interrupts the severity heading on two separate lines. | Check the two populations, savings qualifier, benefit-to-cost ratio, 42% and nested 53%, and both comparison pairs and their qualifiers. Require one coherent reading, meaningful navigation, and an intact severity heading and footnote. |
| VM-005 | High | [`civic-qld-intensive`](../corpus/civic.md), p. 1, map and implementation column | The map marks belong with the reach text. The body extracts place names as scattered paragraphs among broken reach prose and inserts the sponsor logo between place names. No standalone map or equivalent preserves the marks and their location associations. | Keep the reach text contiguous, bind each of the seven map locations to its mark, and keep implementation and sponsor attribution in their source roles. |
| VM-006 | High | [`hal-licenses-slides-fr`](../corpus/variety.md), p. 1, two columns and inset graphic | The definition, licence list, and comparison belong together in the left column, with the deposit cases and advice in the right column. The EPUB puts the cases and advice before the list and separates the comparison image from its source context. Both column labels and the six-row comparison remain raster-only with empty alternative text. Five raster panels are only partially legible. The resource panel wraps every label in one Creative Commons link, so activating Documentation HAL opens the wrong destination. The title is a paragraph, and the package title is the generic authoring title from PDF metadata. | Check left-then-right reading sequence, semantic title and labels, the six licence rows and four permission columns including blank cells, the explanatory panels, and credit. Activate each resource label and check its destination. |
| VM-007 | High | [`hal-licenses-slides-fr`](../corpus/variety.md), p. 1, further-reading and contact box | Four annotated PDF destinations have distinct labels. The EPUB retains only the Creative Commons destination and wraps the entire box in an image-only anchor with an empty alternative. The other three link labels and the contact address remain pixels. The source email line is underlined without a PDF link annotation. | Assert four separate named links with the source URIs and readable contact text. Adding a mail link is an accessibility improvement distinct from annotation retention. |
| VM-008 | High | [`plos-one-0337884`](../corpus/catalog/papers.jsonl), pp. 7–8, equations (20)–(22) | Equations (20) and (21) move the denominator's final 1 outside the grouped denominator as a subscript, leaving a dangling plus. Equation (22)'s PNG stores only a middle strip. The exact solution, most series, and first interval are absent. | Compare each display against the PDF at glyph and grouping level. Verify every row and interval in the packaged (22) image. |
| VM-009 | Medium | `plos-one-0337884`, pp. 3–8, equations (7), (18)–(19), (23), and the display set | Equation (7) is split into text and image with no shared brace. Equation (23) flattens the stacked derivative and splits the group. Eighteen otherwise visually faithful displays are raster-only, without selectable formula text. The (18)–(19) overlap was observed in MuPDF and did not reproduce in Chromium. | Check shared braces, alignment, fraction structure and equation selection independently. Repeat (18)–(19) in supported readers before assigning the overlap to conversion. |
| VM-010 | Medium | `plos-one-0337884`, p. 6, Tables 1–2 | Both tables have explicit coefficient rows and time columns in the source. The EPUB repackages them as blocks without programmatic table header associations. Table 1 leaves the first time header and caption outside the generated block, with first-column values joined to row labels. | Compare every coefficient by row and time column, including the first time column and exponent signs, and verify accessible row and column associations. |
| VM-011 | High | `plos-one-0337884`, pp. 1–2, 6 and 11, active links | The page 1 author identifier and page 11 Figure 7 DOI URI have no matching EPUB anchors. Several separately linked introduction citations share a single reference target, while some target only a page boundary. Figure 1 and Table 1 links share the Table 1 caption target. Figure 7's caption has unrelated links embedded in its numbers, and the DOI's first two digits link to front matter. The source's p. 11 internal annotations belong to the reference list. | Resolve links by label, URI or destination content and page geometry. Test author identifier, Figure 7 DOI, distinct reference numbers, and the Fig. 1 and Table 1 jumps. |
| VM-012 | Medium | `plos-one-0337884`, p. 4, JATS `pone.0337884.e048` | Selectable output uses U+2013 EN DASH in place of the JATS U+2212 MINUS SIGN. The expression still reads as negative one in the PDF and EPUB. | Compare selected Unicode as well as the rendered value. |
| VM-016 | High | `plos-one-0337884`, pp. 1–2, publication sidebar and disclosures | The PDF groups citation, publishing history and copyright in the p. 1 sidebar and continues with disclosures on p. 2. In `OEBPS/ch001.xhtml`, the EPUB starts with publication metadata and breaks the copyright statement just before the article heading, author details and abstract. The rest of the copyright statement and disclosures appear in `OEBPS/ch002.xhtml` between the opening Introduction paragraphs and the perturbation-series subsection. | Require a contiguous copyright statement and a coherent group of publication metadata and disclosures. Keep the article heading with the author details and preserve uninterrupted abstract and Introduction reading order. |

The e011 inline diagnostic on PDF p. 3 flags a closing parenthesis that the PDF and EPUB both show. The bounded JATS serialization lacks it. Treat it as a reference discrepancy. The PLOS report's ten dropped links are a diagnostic total. VM-011 identifies individually verified external link losses and mis-targets. The reported clipped and overprint tokens likewise need comparison to the stored images and visible equations before being counted as missing content.

The first-five character audit found 29 excess case-label repetitions in VM-002. Deleting only the repeated labels and their following spaces lowers the legacy distance from 2,456 to 2,319 edits. A separate block move helps quantify the misplaced implementation text in VM-004 and VM-005, reducing 1,377 edits to 718 with the same characters. For VM-006, all 13 selectable target phrases match exactly, with a different reading order. The other 14 target units have raster counterparts, with five panels only partially legible.

VM-016 splits the PLOS publication metadata around the opening article prose. After excluding only the text of the 18 raster formulas in VM-009 and retaining their numbers, grouping the metadata before the abstract reduces the distance from 4,754 to 3,869 edits. These string simulations leave the legacy comparisons and the output accessibility findings in place. [Character error audit and reproduction command](cer-audit.md)

## 25-PDF pilot

Vermicell returned 18 EPUBs and refused seven inputs. VM-001 covers the slides false positives for `sbc-0087-ar-en`, `sbc-0327-am-en`, `sbc-0302-fa-en`, `sbc-0156-ja-en`, `sbc-0008-so-en` and `sbc-0111-pl-en`. The Finnish leaflet contains visible text in artwork with no extractable text layer on either page. Its `no-text` refusal records the OCR-dependent coverage gap separately. The Orléans sharing handout is an external diagnostic outside the 25-PDF pilot.

| ID | Severity | Source and locator | Expected and observed | Regression check |
| --- | --- | --- | --- | --- |
| VM-017 | Scope limitation | `civic-leaflet-fi`, pp. 1–2 | The illustrated leaflet includes visible introductory text, project names and URLs and a Foundation section. The tested revision has no OCR path for this input, reported `no-text` and returned no EPUB. | For image-only inputs of this kind, require a returned EPUB with recoverable Finnish text and preserve the project name, mark and URL associations, the edit-screen illustration and the Foundation section. |
| VM-018 | High | `libreoffice-calc-reference`, p. 1, Basic, Movement and Selection shortcut cards | The Basic and Movement grids survive in a body raster. The Selection card splits between two paragraphs and a separate final-row crop. The shortcut–action pairs lack accessible grouping. | Check every shortcut and associated action in each of the three named groups, including the Selection card’s final row. Require equivalent programmatic associations for raster content. |
| VM-019 | High | `civic-qld-fire-arabic`, pp. 1–2, three-zero illustration and emergency cards | The standalone three-zero crop clips the upper zero outline and includes neighboring text. The emergency cards’ body text survives with the card boundaries, front/back pairing and four write-in boxes lost. | Confirm a complete crop free of adjacent text. Preserve the two-sided card association, the four labeled write-in areas, and their Arabic reading sequence. |
| VM-020 | High | `civic-qld-image-consent`, pp. 1–2, four source form regions | None of the four groups of fillable controls and fields survives in body flow. The first group becomes a table, splits a permission label across cells and places the first name label inside an image. Signature/date wording survives without distinct signing areas. | Check all four groups for field and label associations, intact permission wording and distinct signature/date areas. |
| VM-021 | High | `civic-wuk-flyer`, pp. 1–2, article screenshot, photographs, captions and footer marks | The article screenshot and caption fragments recur. The HPV micrograph separates the editathon photograph from its caption. Museum and server credits remain inside rasters and lack selectable association with the photos. The CC BY-SA badge and QR code recur. | Keep each photograph with its credit and the screenshot with its companion visual. Assert a single occurrence per source QR and badge and verify that the QR decodes to the URL encoded in the PDF. |
| VM-022 | Medium | `civic-qld-consumer`, pp. 1–2, first footer and second-page wordmark | The first footer landscape, government logo and second-page Fair Trading wordmark interrupt the price-check subsection. | Keep the price-check prose continuous and place each footer and wordmark at its source section boundary. |
| VM-023 | Medium | `cc-open-culture-brief`, p. 2, final copyright line | The CC BY badge is absent in body flow. The adjacent CC BY 4.0 link survives. | Verify the badge and its association with the final copyright line alongside the retained link. |
| VM-024 | High | `plos-one-0337884`, pp. 6–11, Tables 3–5 and Figures 1–7 | Native tables keep the body values but lack row-header associations. Group headers are displaced or conflated. In the fresh EPUB, the top-left header of Table 4 is an empty `th` in `OEBPS/ch002.xhtml#float-p10-2`. Both axis-label formulas from that source cell (row 0, column 0) are missing. The figures survive with caption-like alternatives that omit plotted relationships. | Check each native header against its corresponding source rows and columns, including both Table 4 axes. Require a text equivalent for each plot’s axes, series and principal relationships. See VM-011 for link targets. |
| VM-025 | High | `global-w4407378753`, pp. 1–2, Figures 1–3 and `ch005.xhtml#fnz-2-1` to `#fnz-2-16` | Figure 1 retains its two plotted lines, but its title and part of its note move to the next chapter. Figures 2 and 3 lose both plotted lines each. Titles become chapter headings, and detached axis and legend labels follow the bibliography. | Check each plotted series and its scale, legend, note and caption together. Exclude chart titles and axis labels from article navigation and footnotes. |
| VM-026 | High | `global-w7125795141`, p. 3, Figures 1–2 | The EPUB combines two distinct clinical views under one shortened Figure 1 caption and alternative, then splits the second caption across paragraphs and crosses the two findings. | Preserve a distinct caption and accessible association for each view and its own finding, including when both views share an image. |
| VM-027 | High | `agrmet-2400026`, p. 2, equations (1)–(4) | The first two equations survive as raster. The first has an alternative that scrambles the numerator and division. Equation (3) breaks its fractions and delimiters into detached tokens. Equation (4) flattens a fraction and moves the numerator after the number. | Compare the visual and accessible expression trees, fraction scopes, delimiters and equation number at each location. |
| VM-028 | High | `agrmet-2400026`, Tables 1–4 | Table 1’s cards leave four field labels to be inferred by position. Table 2 stacks years and values inside cells. Table 3 collapses algorithm rows and loses the association between checkmarks and variables. Table 4 merges two value columns and fuses three headers. | Assert the PDF’s row and column mapping, year-to-value correspondence, checkmarks, significance markers and notes. Verify native or equivalent accessible associations independently of numeric retention. |
| VM-029 | High | `global-jstage-corpus`, p. 1 Table 1 and pp. 3–4 Figures 2–3 | The native table makes continuation lines into distinct rows, severing the association with the row’s size and medium. The five chart panels survive, but crops detach the gender, conversation-type and speaker-count legend words. All five panel alternatives are empty. | Keep continuation lines with their logical rows. Check every panel’s complete legend, category-to-bar relation and equivalent description. |
| VM-030 | High | `global-w4312410711`, p. 3 method diagram and p. 6 conclusion | The diagram’s nodes and arrows survive in `ch006.xhtml#fig-p3-3`, ahead of its caption at `#p3-b13`, with an empty alternative. On p. 6 the conclusion heading from the right column interrupts a sentence in the left column. | Keep the diagram, caption and introduction together and provide the directional relations in its accessible equivalent. Read the first column through to its end before opening the conclusion. |

The alignment report is a locator for manual review. The Japanese conversation-corpus article has 32.8% anchored character coverage. With whitespace removed from the normalized target strings and EPUB character stream, each of its 89 unresolved units occurs exactly as a substring. That check establishes character presence and leaves occurrence, reading order, table grouping and chart fidelity to separate checks. For the Calc reference, the 76.0% anchored coverage misses raster content in the shortcut grids as well as the split Selection card. For the Indonesian article, incomplete anchors include body passages with recoverable text and a confirmed column-order defect. The German article’s 99.0% anchored coverage coexists with two missing sets of plotted series. The visual checks for the Arabic fire leaflet, Wikimedia UK flyer, clinical report, banana poster, intensive case management poster and HAL licences identify specific presentation or association defects alongside their order flags. Use source and EPUB evidence to classify individual unresolved units and inversions.

## 50-PDF pilot additions

The following checks use Vermicell revision `1053a24` and the additional PDFs in the 50-document pilot.

| ID | Severity | Source and locator | Expected and observed | Regression check |
| --- | --- | --- | --- | --- |
| VM-031 | High | `sbc-0141-yue-en` and `sbc-0110-uk-en`, pp. 2–13 | Both EPUBs preserve the bilingual story text blocks but drop the 12 interior scene illustrations per edition. The body contains cover and publisher graphics only. Ukrainian story text inherits English and Cantonese is marked with the broader Chinese language tag. | Require 12 scene illustrations in each EPUB, each adjacent to both corresponding passages. Check equivalent descriptions and edition-appropriate language tags. |
| VM-032 | High | `irs-w9-blank-form`, p. 1, delivery instruction and form fields | The delivery instruction is split around the URL and main title. A raster with empty alternative text precedes the title and begins mid-form. It contains the tax classifications, address fields and taxpayer identification number labels and boxes. The first-page reflowed text lacks the separate social security and employer identification number field labels. | Require a contiguous delivery instruction followed by coherent form reading order. Verify selectable labels and associations for the classification, address and identification fields. |
| VM-033 | Medium | `global-w7140114861`, pp. 2–4, §§1.1, 2.1, 3.1 and 4.1 | Four numbered subsection titles are emitted as italic paragraphs and omitted from navigation. Their neighboring numbered subsections appear in navigation. | Check each numbered subsection in the heading structure and navigation against the printed hierarchy. |
| VM-034 | Medium | `specdiv-sd24-11`, p. 2, Table 1 | The accession-group heading spans both columns, but the two specific accession labels are body cells. In the Yamanashi row, the voucher interrupts the latitude–longitude pair. | Require column header associations for both accession values. Keep the Yamanashi coordinate pair intact and adjacent to its locality. |
| VM-035 | Scope limitation | `sbc-0001-bn-en` and `sbc-0158-ur-en`, whole books | Both conversions refuse with W-121. The reports identify Bengali vowel-sign order or mapping and Urdu dots or letter parts mapped as letters. | Compare the visible passages with the extracted Unicode, then require a complete EPUB with correct passages and script shaping when these encodings are supported. |
| VM-036 | High | `civic-wmde-cc-guide`, pp. 4, 5, 7–10 and 12, notes 1–8 | All eight notes lose the same 21 characters from the end of the lead before the clause list. Seven move into the back-of-book note section with working forward and return links. Note 6 remains a plain paragraph followed by a list item in `ch005.xhtml`, starting at `#p9-b8`. It has no typed marker and note pair. | Compare all eight normalized note bodies with the PDF, including the lead and list. Check the eight markers against the source offsets and verify that each link visits its own full note body and returns to its original marker. Accept after-paragraph, section-end, or book-end placement when the relationships hold. |

VM-001 also affects `sbc-0004-ja-en`, `sbc-0006-pa-en` and `sbc-0089-ar-en` in the expanded pilot. W-93 classifies each as slides. The exact PDFs contain a story cover followed by paired scene illustrations and bilingual passages.

The Cantonese story has 80.6% anchored character coverage. With Unicode NFKC normalization and whitespace removed, the selectable EPUB stream contains all 12 unresolved Cantonese passages as exact substrings. This diagnostic accounts for compatibility punctuation in the alignment and leaves the missing illustrations in VM-031 as a separate defect. The French article has 100% anchored character coverage despite the missing heading semantics in VM-033.

## Narrow-view browser findings

The five-document render pilot used the same pinned Vermicell artifacts as the 50-PDF matrix. Chromium 159 rendered the EPUB spine with packaged styles at 360 and 800 CSS px and with 100% and 200% computed text sizes. An instrumented replay confirmed positive horizontal scroll positions in every overflow chapter and found selectable text extending past the available width. The probe recorded no text or image clipping in these rows. These are sideways-scroll failures under the tested font-size override. EPUB reading systems can alter line breaking, fonts and scrolling behavior. [Render method and replay command](render-probe.md)

| ID | Severity | Source and locator | Expected and observed | Regression check |
| --- | --- | --- | --- | --- |
| VM-037 | Medium | `civic-wmde-cc-guide`, `OEBPS/ch002.xhtml`–`ch007.xhtml` | At 360 CSS px and 200% text size, six chapters require sideways scrolling. In `ch002.xhtml` (spine item 3), the title, body and a list item extend beyond the 345 CSS px content viewport. The scrollable width is 449 px. In `ch003.xhtml`, a heading extends to 573 px. | Render at 360 CSS px with both text sizes. Check headings, prose, lists and links across all six chapters for wrapping within the viewport while preserving their text and targets. |
| VM-038 | Medium | `civic-qld-banana`, `OEBPS/ch004.xhtml` | At 360 CSS px and 200% text size, the displayed URL in a paragraph extends the scrollable width from 345 to 659 px. A heading also extends beyond the viewport. | Check that the URL and heading wrap within the viewport at enlarged text size while preserving the URL characters. |
| VM-039 | Medium | `plos-one-0337884`, `OEBPS/ch001.xhtml`–`ch005.xhtml` | At 360 CSS px and 200% text size, five chapters require sideways scrolling. The browser found out-of-viewport text in links, headings and a paragraph. A fitted table also extends past the viewport in `ch002.xhtml`. In `ch005.xhtml`, visible text in a link extends the scrollable width from 345 to 657 px. | Check links and prose wrap at 200% and the fitted table retains its cells and headers without widening the entire chapter. If the table needs two-dimensional scrolling, keep scrolling local to the table. |
| VM-040 | Closed, benchmark false alarm | `plos-one-0337884`, pp. 2–3, e006 and e013 | Two blind readers accepted the standard derivative form `dᴮ/dtᴮ` with matching orders. | Accept that notation while rejecting changed orders or missing scripts. See [reader challenge](reader-challenge.md). |
| VM-041 | Medium | `plos-one-0337884`, p. 10, Table 5, e228 and e229 | The group label ℬ=1.9 and the first column label t share a single cell. The source places them on separate header rows. Both expressions survive. Their distinct header positions are lost. | Preserve both header levels and associate each with the proper cells. Check location separately from notation. |

## Deferred eight-paper findings

| ID | Severity | Locators and observations | Regression check |
| --- | --- | --- | --- |
| VM-013 | Medium | `plos-one-0315505` numbered subsections 2.1, 4.1 and 7.1–7.3 share the parents' levels. Both unnumbered children of the numerical examples section in `plos-one-0321778` share their parent's level. The seven failures persist in standard and narrow editions. Five additional public cases observed at baseline `2124cae` are `biodicon-2957435` §2.2, `global-jstage-jglue` §§2–4, `couperin-open-licences` §1, `yyutbd-3895323` §2 and `civic-digital-rights-es` §3.2. | Assert direct parent–child levels in spine and navigation. Use source hierarchy and distinguish missing headings from emitted headings with wrong levels. |
| VM-014 | Medium | `plos-one-0315505` pp. 14 and 26. The casing-corrected EPUB promotes pieces of the p. 14 characteristic equation and p. 26 equation (92) to headings. Real numbered headings retain their levels. The revised navigation has 39 entries versus 42 at baseline, with zero broken targets in both editions. | Confirm formulas stay out of the heading inventory and navigation while real sections keep their identities and hierarchy. |
| VM-015 | High | `plos-one-0315505` pp. 2, 18 and 31, JATS e004, e173–e174, e176, e292–e293 and e296. The seven PDF-reviewed residuals replace script letters with plain letters, Greek indices with Latin letters, or punctuation and operators with malformed sequences. The earlier casing corrections restored the reviewed lower-case indices and function name. | Compare source glyphs and mathematical roles against selectable text for these seven formulas. Preserve the corrected case as well as delimiters, inequality, equality and ellipsis. |

The eight-paper standard-edition report records 166 anchored exact matches, 150 differences and 139 unresolved checks after the casing correction. The narrow edition has the same counts. The 150 is a diagnostic backlog, distributed as follows.

| Corpus ID | Differences |
| --- | ---: |
| `plos-one-0315505` | 7 |
| `plos-one-0318157` | 3 |
| `plos-one-0321154` | 36 |
| `plos-one-0321778` | 13 |
| `plos-one-0337884` | 2 |
| `plos-one-0346080` | 40 |
| `plos-one-0347322` | 10 |
| `plos-one-0354246` | 39 |

Use the formula ID and surrounding prose to locate each difference in JATS and the EPUB. Compare with the exact PDF at that location before assigning severity. VM-012, the e011 reference discrepancy, and the seven VM-015 residuals already have PDF evidence.

## Prospective 20-document audit

The [new selection](prospective20-selection.json) records source URLs and hashes. These observations use converter revision `1053a24`. Formula numbers refer to publisher inline formula identifiers.

| ID | Severity | Where | Observed problem | Regression check |
| --- | --- | --- | --- | --- |
| VM-001 recurrence | Critical | Nine of ten bilingual stories | W-93 classified French, Arabic, Bengali, Japanese, Swahili, Chinese, Urdu, German and Spanish bilingual editions as slides. Only Ukrainian–English returned an EPUB. | Distinguish illustrated narratives from slides, verify text and scene order in both languages and check genuine slides separately. |
| VM-042 | High | `plos-one-0315507`, p. 8, e043 | The visible random-choice equation becomes a sequence with a quarter sign and incorrect parentheses. The bad characters already appear in extracted PDF text. | Compare glyph mapping with the page. Preserve formula imagery when the text cannot be recovered reliably. |
| VM-043 | High | `plos-one-0315508`, p. 17, e030–031 | Both exponents lose the minus in −1. The PDF extraction gives a null character before the digit. | Check the sign and exponent attachment against the visible formula. |
| VM-044 | High | `plos-one-0337887`, e006, e031, e032, e035, e068 and e076 | Subscripts become ordinary baseline characters. On p. 4 the w in the subscript of h sits on the same baseline as h. | Preserve the baseline relationship and check analogous superscripts and neighboring text. |
| VM-045 | High | `plos-one-0337893`, e001–002, e004 and e053 | Subscripts flatten in the first two formulas, a subtraction sign joins a subscript in e004, and e053 loses an outer exponent and damages a fraction. | Check script extent, outer exponent and fraction grouping independently. |

Two additional flags in the last paper, e009 and e013, concern valid notation. They are benchmark discrepancies. See the [frozen comparison](prospective20.md).

## Follow-up reading audit

The [audit](reading-audit.md) also detected the stored strip in VM-008. The matching region covers 16.1% of the source equation’s ink.

| ID | Severity | Example | Observation | Follow-up |
| --- | --- | --- | --- | --- |
| VM-046 | High | `plos-one-0315512` | Six passages match only after ignoring case. For example, italic `gyrA` in the source becomes `GYRA` in the EPUB markup. | Preserve the original capitalization independently of italic styling and verify against the printed page. |
| VM-047 | High | Shared prospective titles | Ten titles overflow at 360 px at both text sizes. Seven overflow at 800 px with doubled text. Across all tested Vermicell settings, 565 of 982 outside text runs look like URLs and 130 are classified as table content. | Inspect line breaking for long links and table sizing. Check doubled text at both widths and retain the full selectable content. |
| VM-048 | High | `plos-one-0337893`, next to e014, chapter 5 | An extra ∣ follows “predicts the” at the end of a paragraph. The source continues directly with “CEP well”. The conditional bar inside the nearby call is already present. | Check for duplicate or displaced operators outside the formula as well as within its bounds. |
| VM-049 | High | `plos-one-0337893`, e044, chapter 5 | The output places a subscript k immediately after the prose word “of” before ∈. Publisher MathML for this slot contains only ∈. | Check attachment to the previous line and adjacent formulas. Verify against the visible PDF before assigning a cause. |
| VM-050 | High | `plos-one-0337893`, p. 7, e036–037 | The product and its following explanation both print R with a lowered S. The EPUB stores both as baseline RS even though the subscript SS on Σ survives. | Check subscript attachment for adjacent bold italic identifiers and preserve the separate roles of R and S. |

The [page 7 comparison](dense-math.md) confirms the k in VM-049 belongs on the closing bracket of e053 in VM-045. The PDF and publisher MathML agree on the exponent.

## Cross-publisher check

| ID | Severity | Example | Observation | Follow-up |
| --- | --- | --- | --- | --- |
| VM-051 | High | [iScience article](https://doi.org/10.1016/j.isci.2025.111826), PDF p. 17, source paragraph 81 | The page shows δ with subscript ABC followed by 0.05 and 0.1. The EPUB retains the subscript but substitutes d for δ and prints 0:05 and 0:1. The same character changes appear in the PDF text extraction. | Compare the visible glyphs and the text mapping. Check the effect on nearby numbers, including genuine times and ratios, before changing punctuation handling. |

## Fresh 25-document comparison

Two independent article pages show an extra space after a hyphen in Vermicell
1053a24. On both pages the PDF renders the compound on one line. PyMuPDF
extracts a visible hyphen followed by U+00AD at the affected boundary. Check
how extraction and joining handle adjacent hyphens and discretionary markers.
The extraction pattern is a clue and does not establish the cause.

| ID | PDF | Visible PDF text | EPUB text | Prose verdict |
| --- | --- | --- | --- | --- |
| VM-052 | [EEG study](https://doi.org/10.7554/elife.108049), p. 13, paragraph 23 | signal-to-noise | `signal-to- noise` | Failed |
| VM-053 | [Spinal network study](https://doi.org/10.7554/elife.106658), p. 13, paragraph 42 | multi-segment | `multi- segment` | Unknown |

Preserve genuine spaces in suspended compounds and test ordinary hyphens,
line-end word wrapping and repeated markers separately. The [review](fresh25.md)
also records a benchmark false alarm on a correctly superscripted calcium ion.

## Multi-level table headers

**VM-054 · Loss of second-level header semantics.** In the
[KomoTrip paper](https://doi.org/10.7717/peerj-cs.3350), PDF page 35,
Table 11, the p-value heading spans two columns. The publisher XML groups
both header rows in the table head. Vermicell 1053a24 preserves the column
span and visually bold labels, but puts “Fitness value” and “Running time”
in ordinary data cells in the body. They lose the header roles needed for
programmatic navigation. The cell values survive this comparison.

Check grouped headings with several levels, blank corner cells and numeric
data immediately below the header. Include tables with bold first data rows
so that emphasis alone cannot classify a row as a heading.

## A final table row becomes prose

**VM-055 · Third-person forms leave the table.** In the
[Spanish textbook](https://openlibrary-repo.ecampusontario.ca/jspui/bitstream/123456789/1603/5/Introduccion-al-Espanol-1646065549.pdf#page=114),
Table 6.5 on PDF page 114 has three columns and three data rows. Publisher
HTML table 29 agrees. In Vermicell 1053a24 the eleventh native table stops
after the second-person row. The following block retains the third-person
words, with the row label after the first Spanish and English pair. The words
survive while the cell associations disappear. All three column headers also
lose their explicit scope. Test multi-line final rows followed by another
table, including cases where a real prose paragraph follows the grid.

## Two neighboring headers merge

**VM-056 · Six data columns under five header cells.** On PDF page 7 of the
[DCPR paper](https://doi.org/10.1186/s12859-025-06363-2), Table 3 has six
column headings. In Vermicell 1053a24 the headings “Total samples” and
“Normal” share one cell. All three data rows preserve their six individual
cells in order. Compare the widths and positions of header cells with the
body columns and include genuine spanning headers as a negative control.

## Wrapped cell content becomes a separate row

**VM-057 · Cell fragments move to unlabeled rows.** In Vermicell 1053a24,
five changed cells in three book tables retained the words across adjacent
rows but broke the original associations. The [book inventory](fresh25-books.json)
uses one-based HTML table positions. PDF page numbers below count from the
first page of the file.

| Edition | HTML table | PDF page | Observed EPUB behavior |
| --- | ---: | ---: | --- |
| BCcampus Self-Publishing Guide | 12 | 142 | The first two entries of a five-item ordered list precede the labeled row containing items 3–5. Literal numbers and breaks replace list markup. |
| BCcampus Self-Publishing Guide | 16 | 175 | Change descriptions for versions 1.2 and 1.3 each start in a separate unlabeled row. |
| Rebus Philosophy of Mind | 2 | 97 | The affected-pages header and the version 1.1 description each break across two rows. |

Check the continuation of text within the same cell before creating a new
row. Include genuine sparse rows and list-bearing cells in the controls.

## Boxed examples become table images

**VM-058 · Selectable prose becomes pixels.** On PDF page 145 (printed
page 113), Vermicell `1053a24` puts the boxed example about machined parts
and its data table into a single image. The alternative text and caption
give only the table label, “Tableau 2.2.4.1”. On PDF page 308 (printed
page 276), the boxed grinding example becomes a table image with empty
alternative text. In both locations the publisher PDF has selectable
paragraphs, and the EPUB images visibly contain those paragraphs while
the surrounding XHTML omits them. [Machined parts example](https://openlibrary-repo.ecampusontario.ca/jspui/bitstream/123456789/2185/2/Introductionauxmethodesstatistiqueseningenierie-PDF.pdf#page=145) · [Grinding example](https://openlibrary-repo.ecampusontario.ca/jspui/bitstream/123456789/2185/2/Introductionauxmethodesstatistiqueseningenierie-PDF.pdf#page=308)

Check that the example heading and paragraphs remain selectable and in
reading order. Preserve the data table or equation separately, and include
both a boxed example with a table and one with equations in the check.

## Lost table content and header associations

**VM-059 · A numbered anatomy entry disappears from its grid.** In
Vermicell `1053a24`, the top-left cell of the Venous Circulation table is
empty on PDF page 132 (printed page 116). The PDF and companion HTML put
item #19, ascending lumbar veins, in that cell. The other 18 populated
cells and the intentional bottom-right blank survive. A separate glossary
entry names the veins, so test the numbered label and its position in the
grid. Use the intentional blank as a control. [Human Anatomy Lab Manual, PDF p. 132](https://openlibrary-repo.ecampusontario.ca/jspui/bitstream/123456789/576/4/Human-Anatomy-Lab-Manual-1556287630.pdf#page=132)

**VM-060 · Training and Testing lose their column groups.** Table 3 on
PDF page 9 labels two groups of four model columns. Vermicell `1053a24`
puts “Training”, “Testing” and “Periods” on separate lines above the table.
The table begins with two identical sets of four model headings, and the
values stay in source order. Check that each group label is associated
with all four of its columns while keeping the individual model headers.
Include a single-level table such as the energy-source table on PDF page 5
as a control. [Model comparison, Table 3](https://doi.org/10.3389/fpls.2023.1143462) · [Energy sources, Table 1](https://doi.org/10.1016/j.heliyon.2018.e00854)

**VM-061 · Anatomy entries become column headings.** The four Taste and
Smell grids on PDF page 93 (printed page 77) have only ordinary data cells
in the companion HTML. Vermicell `1053a24` turns the three first-row
entries of each grid into headers. In the Taste Pathway grid, for example,
the facial nerve, vagus nerve and primary gustatory area become headers
for the row below. Across the four grids, all 30 numbered entries and
three intentional blanks retain their positions. Check that all four
grids retain their data-cell roles. Use a table with genuine column
headings as a control. [Human Anatomy Lab Manual, PDF p. 93](https://openlibrary-repo.ecampusontario.ca/jspui/bitstream/123456789/576/4/Human-Anatomy-Lab-Manual-1556287630.pdf#page=93)

## Figure captions and crop boundaries

**VM-062 · Simulator caption attaches to the adjacent table.** On PDF
page 3, both simulator photographs, their panel labels and all three
dimension annotations survive in a single image. Vermicell `1053a24`
leaves that image without a caption and puts the Figure 2 label and side
view description on the Table 1 image as its caption and alternative
text. The front view description becomes a separate list item with a
duplicated “(b)” marker. Check that the two panels share their full caption
and Table 1 retains its own caption. Figure 1 on PDF page 2 retains its
own image and caption and can serve as a control. [Landslide simulator, Figures 1–2 and Table 1](https://doi.org/10.1038/s41597-025-05948-z)

The same error recurs on PDF page 4. Figure 3 shows a geogrid. In
`ch005.xhtml`, the geogrid image has no caption. The following image
of sprinkler equipment (Figure 4) carries the geogrid caption and
alternative text. The actual Figure 4 caption survives as a separate paragraph.
Check both the visible caption and alternative text for each image on
pages containing two consecutive figures.

**VM-063 · Rotated page furniture enters a figure image.** Figure 4 on
PDF page 9 keeps all six panels, their axes and shared legend in Vermicell
`1053a24`. The EPUB crop also includes the rotated publisher sidebar and
page number. The image links to the journal homepage. Check that the
crop excludes the sidebar and page number while retaining the right-hand
panel labels and the complete legend. Use a figure with labels close to
the crop boundary to guard against trimming chart text. [Social learning, Figure 4](https://doi.org/10.1098/rsos.261578)

## Illustrated story prose

**VM-064 · A Plains Cree story refrain is dropped as a running head.**
The publisher HTML and PDF agree on a refrain on PDF pages 5, 9, 13 and 26.
On each page, the refrain occupies a separate text block near the top.
Vermicell `1053a24` records four `W-19` running-head drops for those
passages. The refrain is absent from selectable spine text. Test that
all four body occurrences survive in order and that genuine repeating
headers and standalone page numbers are still removed. [Publisher story](https://indigenousstorybooks.ca/stories/crk/0004/) · [PDF page 5](https://indigenousstorybooks.ca/pdf/crk/crk-0004_seasons.pdf#page=5) · [Round 58](round58-stories.md#direct-inspection)

**VM-065 · Two Dinka word spaces disappear.** The Dinka passage on PDF
page 2 begins with three words separated by spaces in both the publisher
HTML and PDF text. In Vermicell `1053a24`, the start of that passage is
one uninterrupted text run after the empty page-break marker in paragraph
`p2-b1` of `OEBPS/ch002.xhtml`. Adding two spaces recovers the complete
passage. Check those spaces with controls for a correctly joined
formatting run inside a word and for ordinary separators elsewhere in
the bilingual paragraph sequence. [Publisher story](https://lidastories.net/uk/stories/din/0014/) · [PDF page 2](https://lidastories.net/media/editions/bilingual/din-en/0014_malik-bilingual_din-en.pdf#page=2) · [Round 58](round58-stories.md#direct-inspection)

The converter also refused both the Arabic–English and Bengali–English
story PDFs. The archived reports record `garbled` (`W-92`) and
`broken-text` (`W-121`), respectively. Both language halves were
unavailable in each refusal. The primary-language passages use
publisher-only evidence, and the English passages have direct PDF-text
evidence. These are coverage limitations. [Round 58](round58-stories.md)
