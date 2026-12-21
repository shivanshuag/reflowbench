# PLOS JATS structure pilot

The eight local JATS files match the SHA-256 values in [the source draft pilot](source-draft-pilot.json). They contain 124 body sections, 45 tables and 51 figures. The 860 body cross-references resolve to 532 body targets and 330 targets outside the body. One cross-reference names three targets. Every target resolves uniquely in these inputs. [Per-article counts](structure-pilot.json)

Run `python scripts/jats_structure.py local/jats work/structure` from the repository root. The command emits public counts and writes the text-bearing records under the local work directory. Those records include section parentage and headings, figure labels and captions, table wrappers and captions, and table rows with cell text, header roles and declared spans. Nested tables have separate rows. Each cross-reference records its containing section and individual target status, including missing and ambiguous IDs.

These inventories reflect the JATS body hierarchy. The JSON preserves declared table spans as source attributes and leaves visual grid reconstruction for review. PDF placement, fidelity, and reading order remain unreviewed.
