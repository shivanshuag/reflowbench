# Alternative placements on five documents

The [placement review](placement-rules5.json) adds eight licensed text moves for five groups. It applies the same source-based boundaries to each converter. The rules were added after the pilot and remain exploratory. Each review pins the effective graph in the [DocLang bundle](doclang.md). The sealed inputs and earlier published reports remain reproducible.

| Source | Also accepted | Still required |
| --- | --- | --- |
| PLOS mathematics article | Put the complete publication sidebar after the abstract. Place the competing interests statement there, after author contributions before the references, or after the final reference. | Keep the sidebar internally ordered. If both move after the abstract, the declaration follows the sidebar. Preserve section order and uninterrupted prose. |
| German licensing guide | Place the publisher statement and imprint together after the title or at the end. | Preserve the key points and main argument. The eight notes retain their existing location and link checks. |
| Queensland poster | Put both institutional credits in order below the title. | Keep case evidence and captions associated. The credit rule grants no permission to move chart labels or values. |
| French licensing diagram | Put the institutional wordmark immediately after the title and before the dated credit. | Preserve the licence comparison and its explanations. |
| Arabic–English story | Keep the existing rules. The closing credits omit the language and reading-level information carried by the cover credit. | Preserve the cover information, each Arabic–English pair and the order of scenes. |

## How to read the results

A group can be in its original position (`canonical`), occupy a reviewed alternative, be demonstrably misplaced (`invalid`), or lack sufficient evidence (`unresolved`). An alternative needs unique, complete text blocks in order, with the named neighboring anchors. A null boundary means the beginning or end. Only groups explicitly licensed for the same gap can share it in source order. Printed separators and page numbers around the original German imprint do not by themselves imply an order error. Content and furniture checks still apply.

The scorer changes only the affected order constraints and checks that all required paths among stationary elements survive. An unresolved group gets no placement exemption. The normal rules for text coverage, split and merged paragraphs, note links, headings and navigation remain in force. `member_text` separately counts matches and missing selectable occurrences under the existing normalization policy. Text can survive without a unique block location. A missing selectable match alone cannot distinguish deletion from a transcription change or a picture of text.

The [replay](placement5.json) covers 14 returned EPUBs and one refusal. Across 15 group checks, one German imprint was confirmed in its original position, two declarations were misplaced, and 12 checks lacked complete placement evidence. No returned EPUB demonstrated a complete licensed move. The aggregate prose-flow and main-order numbers therefore stayed unchanged. These are diagnostics alongside existing scores. Figure, table and image-only placement require separate evidence.

## Controlled changes

On a temporary copy of the pinned PLOS Vermicell EPUB, the declaration interrupted the Introduction. Moving the existing paragraph `p2-b4` from `OEBPS/ch002.xhtml` to follow abstract paragraph `p1-b15` in `OEBPS/ch001.xhtml` repaired that placement. A separate copy omitted the paragraph. The rest of the sidebar still lacked two exact block witnesses in every version. See [VM-016](vermicell-findings.md).

| Version | Declaration | Complete selectable passages | Unknown passages |
| --- | --- | ---: | ---: |
| Original | Invalid | 77/110 | 24 |
| Moved after abstract | Accepted | 77/110 | 24 |
| Deleted | Unmatched | 76/110 | 25 |

The [source-based controls](../scripts/placement_controls.py) exercise all eight approved alternatives and one joint move. Negative controls cover five wrong destinations, three reversed groups, eight member deletions, six body deletions, six body reversals, and four further body reversals alongside accepted moves. These are controlled variants generated from reviewed text. They do not estimate a converter's error rate.

## Replay

From the checkout with the pinned five-document review materials and converter artifacts, run the following commands.

```sh
python -m scripts.placement_pilot --output work/placement5.json
cmp work/placement5.json docs/placement5.json
python -m unittest discover -s tests -p 'test_placement*.py'
```

For a new EPUB, select the document's `groups` only after checking the effective graph digest. Pass that list as `placement_rules=` to both `semantic_score.score_epub` and `reading_flow.score_flow`. Each returns a `placement_order` diagnostic indexed in policy order. Omitting the argument reproduces the earlier scoring procedure. Use `reading_text.score_text` and `layer_content.score_epub` independently to assess complete occurrences.
