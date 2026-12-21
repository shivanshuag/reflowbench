# Storybooks Canada bilingual edition alignment

The saved publisher HTML and full model draft agree under NFC on all 32 passages across PDF pages 2–9 of both editions. Thirty-one passages match code point for code point after removing the HTML heading's surrounding markup whitespace and the draft region's line delimiters. Arabic page 2 has a canonically equivalent combining-mark order. Both Persian copies have one U+200C zero-width non-joiner on each of pages 3–6. The NFC check preserves these characters.

Every original and English pair matches on the corresponding numbered HTML anchor. The Arabic pairs on pages 3 and 5 and the Persian pairs on pages 2 and 7 are identical within their respective editions, so passage text alone cannot detect swaps within either repeated pair. Illustration filename numbering agrees with the HTML anchors. Illustration content and PDF placement remain unverified.

The bound PDFs independently corroborate all 16 English passages through their text layers after joining extraction line breaks with spaces. The extracted English follows the dot separator and precedes the expected printed page number on each page. The original-language text layers use presentation forms and give no exact matches after joining lines. Some Arabic extraction also contains control codes. The original passages therefore have HTML-to-draft agreement only and require independent PDF review.

The JSON includes input hashes, per-passage and extracted-page digests, and hashes for draft cover, colophon, separators, printed numbers and graphic regions outside the passage comparison. It also records excluded French, illustration tags including their alt text, and HTML cover and colophon fragments. The whole-HTML hash covers surrounding web controls. The draft remains unreviewed.

The full local draft packs used for this audit are unpublished. Each pack requires a candidate-ID directory containing `reference.txt`, `plan.json`, and `evidence.json`. Place each saved publisher HTML and exact bilingual PDF in its corresponding input directory and name the files by candidate ID with `.html` or `.pdf`. Compare regenerated output with [the recorded report](story-alignment.json) using its PyMuPDF version.

```sh
python scripts/align_stories.py --html-dir local/html --draft-dir local/drafts --pdf-dir local/pdfs
```

The [public excerpt verifier](../scripts/verify_bilingual_excerpts.py) compares the two checked-in excerpt pairs per story with saved publisher HTML. It runs as `python scripts/verify_bilingual_excerpts.py local/html`.
