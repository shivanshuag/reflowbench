#!/usr/bin/env python3
"""Compare the two retained Storybooks Canada excerpts with saved publisher HTML."""

import argparse
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
from unicodedata import normalize


STORY_IDS = ("sbc-0087-ar-en", "sbc-0302-fa-en")
STORY_HEADING = re.compile(r'\btxt (def|l1)"><h3\b[^>]*>([^<]+)</h3>')


def verify(candidate_id: str, reference: bytes, publisher: bytes) -> dict:
    # The checked-in format repeats original text, separator, translation,
    # and a printed page number. Only the two passage lines enter comparison.
    lines = reference.decode("utf-8").splitlines()
    if len(lines) != 8 or any(
        lines[offset + 1] != "•••" or not lines[offset + 3].isdecimal()
        for offset in (0, 4)
    ):
        raise ValueError(f"{candidate_id}: expected two bilingual reference units")
    retained = [lines[index] for index in (0, 2, 4, 6)]
    headings = STORY_HEADING.findall(publisher.decode("utf-8"))[:4]
    if [role for role, _ in headings] != ["def", "l1", "def", "l1"]:
        raise ValueError(f"{candidate_id}: expected two alternating publisher passage pairs")
    passages = []
    for index, (draft, (_, heading)) in enumerate(zip(retained, headings, strict=True)):
        source = unescape(heading).strip()
        passages.append({
            "pair": index // 2 + 1,
            "language_role": "original" if index % 2 == 0 else "english",
            "exact": draft == source,
            "nfc": normalize("NFC", draft) == normalize("NFC", source),
            "draft_zwnj_count": draft.count("\u200c"),
            "publisher_zwnj_count": source.count("\u200c"),
        })
    return {
        "candidate_id": candidate_id,
        "reference_sha256": sha256(reference).hexdigest(),
        "publisher_html_sha256": sha256(publisher).hexdigest(),
        "passages": passages,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html_directory", type=Path)
    args = parser.parse_args()
    drafts = Path(__file__).resolve().parents[1] / "corpus/drafts"
    try:
        checks = [
            verify(candidate_id, (drafts / candidate_id / "reference.txt").read_bytes(),
                   (args.html_directory / f"{candidate_id}.html").read_bytes())
            for candidate_id in STORY_IDS
        ]
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    passages = [passage for check in checks for passage in check["passages"]]
    print(json.dumps({
        "passages": len(passages),
        "exact_matches": sum(passage["exact"] for passage in passages),
        "nfc_matches": sum(passage["nfc"] for passage in passages),
        "checks": checks,
    }, indent=2))
    return 0 if all(passage["nfc"] for passage in passages) else 1


if __name__ == "__main__":
    raise SystemExit(main())
