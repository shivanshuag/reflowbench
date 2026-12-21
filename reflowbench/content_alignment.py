"""Align editorial units to character spans without assuming output order."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from functools import lru_cache
import re
import unicodedata

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein


_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def _numeric_template(text):
    return _NUMBER.sub("#", text), Counter(_NUMBER.findall(text))


def _supports_sibling(phrase, observed, templates):
    template, numbers = templates[phrase]
    if not numbers:
        return False
    _, observed_numbers = _numeric_template(observed)
    for other_template, other_numbers in templates.values():
        if not other_numbers or other_numbers == numbers:
            continue
        sibling_evidence = (other_numbers - numbers) & observed_numbers
        own_evidence = (numbers - other_numbers) & observed_numbers
        if (
            sibling_evidence.total() > own_evidence.total()
            and fuzz.ratio(template, other_template, score_cutoff=90)
        ):
            return True
    return False


def _word_character(character):
    return unicodedata.category(character)[0] in "LMN" or character == "_"


def _occurrences(phrase, text):
    start = text.find(phrase)
    while start != -1:
        end = start + len(phrase)
        if (
            (start == 0 or not (_word_character(text[start - 1]) and _word_character(phrase[0])))
            and (end == len(text) or not (_word_character(text[end]) and _word_character(phrase[-1])))
        ):
            yield start, end
        start = text.find(phrase, start + 1)


@lru_cache(maxsize=4096)
def _unsegmented(character):
    return unicodedata.name(character, "").startswith(
        ("CJK ", "HIRAGANA ", "KATAKANA ", "THAI ", "LAO ", "MYANMAR ", "KHMER ")
    )


def _compact(text):
    offsets = [i for i, character in enumerate(text) if not character.isspace()]
    return "".join(text[i] for i in offsets), offsets


def _compact_occurrences(key, text, compact_text, offsets):
    def boundary(left, right):
        # Short labels still require conventional word boundaries.
        return (
            not (_word_character(left) and _word_character(right))
            or (len(key) >= 8 and (_unsegmented(left) or _unsegmented(right)))
        )

    start = compact_text.find(key)
    while start != -1:
        a, b = offsets[start], offsets[start + len(key) - 1] + 1
        if (a == 0 or boundary(text[a - 1], text[a])) and (
            b == len(text) or boundary(text[b - 1], text[b])
        ):
            yield a, b
        start = compact_text.find(key, start + 1)


def _overlap(first, second):
    return first[0] < second[1] and second[0] < first[1]


def _words(text):
    words = []
    for match in re.finditer(r"\S+", text):
        key = "".join(c for c in match[0] if _word_character(c)).casefold()
        if key:
            words.append((key, match.start(), match.end()))
    return words


def _index(words):
    index = defaultdict(list)
    keys = [word[0] for word in words]
    for size in (1, 2, 3):
        for i in range(len(keys) - size + 1):
            index[tuple(keys[i:i + size])].append(words[i][1])
    return index


def _nearby(boundaries, left, right, estimate):
    nearby = boundaries[bisect_left(boundaries, left):bisect_right(boundaries, right)]
    return sorted(nearby, key=lambda position: abs(position - estimate))[:8]


def _fuzzy(phrase, text, index, available, starts, ends):
    words = _words(phrase)
    if len(words) < 2:
        return []
    keys = [word[0] for word in words]
    seeds = []
    for size in (3, 2, 1):
        for i in range(len(keys) - size + 1):
            key = tuple(keys[i:i + size])
            hits = index.get(key, ())
            if 0 < len(hits) <= 24 and (size > 1 or len(key[0]) >= 4):
                seeds.append((-size, len(hits), words[i][1], hits))
    budget = max(1, len(phrase) // 4)
    radius = max(8, budget + 4)
    windows = []
    for _, _, offset, hits in sorted(seeds):
        for hit in hits:
            estimate = hit - offset
            if any(abs(estimate - previous) <= radius // 2 for previous in windows):
                continue
            windows.append(estimate)
    candidates = {}
    expected_keys = set(keys)
    edge_size = max(1, (len(keys) + 2) // 3)
    leading_keys = set(keys[:edge_size])
    trailing_keys = set(keys[-edge_size:])
    for estimate in windows:
        left = max(0, estimate - radius)
        right = min(len(text), estimate + len(phrase) + radius)
        for start, end in available(left, right):
            if end - start < len(phrase) - budget:
                continue
            alignment = fuzz.partial_ratio_alignment(phrase, text[start:end], score_cutoff=74)
            if alignment is None:
                continue
            approx_start = start + alignment.dest_start
            approx_end = start + alignment.dest_end
            first = set(_nearby(starts, start, end, approx_start))
            last = set(_nearby(ends, start, end, approx_end))
            first.update(_nearby(starts, start, end, estimate))
            last.update(_nearby(ends, start, end, estimate + len(phrase)))
            for a in first:
                for b in last:
                    if abs(b - a - len(phrase)) > budget or (a, b) in candidates:
                        continue
                    observed = text[a:b]
                    edits = Levenshtein.distance(phrase, observed, score_cutoff=budget)
                    if edits > budget:
                        continue
                    observed_keys = [word[0] for word in _words(observed)]
                    shared = expected_keys.intersection(observed_keys)
                    observed_edge = max(1, (len(observed_keys) + 2) // 3)
                    leading_shared = leading_keys.intersection(observed_keys[:observed_edge])
                    trailing_shared = trailing_keys.intersection(observed_keys[-observed_edge:])
                    if (
                        len(shared) < max(2, (3 * len(expected_keys) + 4) // 5)
                        or len(leading_shared) < max(1, (len(leading_keys) + 1) // 2)
                        or len(trailing_shared) < max(1, (len(trailing_keys) + 1) // 2)
                    ):
                        continue
                    candidates[a, b] = edits
    return sorted((edits, a, b) for (a, b), edits in candidates.items())


def align(units, text):
    """Return one match per resolved unit, unresolved IDs, and leftover output spans.

    Inputs are NFC with whitespace collapsed. Offsets index the supplied output.
    Exact repeated units pair in order when occurrence counts agree. Ambiguous
    matches stay unresolved, and an output span can only be assigned once.
    """
    groups = defaultdict(list)
    for unit in units:
        if unit["text"]:
            groups[unit["text"]].append(unit["id"])
    matches = {}
    claimed = []
    ambiguous = []
    ambiguous_ids = set()

    def claim(identifier, start, end, method, edits):
        claimed.append((start, end))
        matches[identifier] = {
            "id": identifier, "start": start, "end": end, "method": method, "edits": edits,
        }

    compact_text, offsets = _compact(text)
    compact_groups = defaultdict(list)
    for phrase, ids in groups.items():
        key = "".join(phrase.split())
        if key:
            compact_groups[key].append((phrase, ids))

    for key, entries in sorted(compact_groups.items(), key=lambda item: -len(item[0])):
        spans = [
            span for span in _compact_occurrences(key, text, compact_text, offsets)
            if not any(_overlap(span, other) for other in claimed + ambiguous)
            and (len(key) >= 8 or any(text[span[0]:span[1]] == phrase for phrase, _ in entries))
        ]
        # A whitespace-normalized collision does not identify individual units.
        if len(entries) == 1:
            phrase, ids = entries[0]
            if len(spans) == len(ids) and not any(
                _overlap(first, second) for first, second in zip(spans, spans[1:])
            ):
                for identifier, (start, end) in zip(ids, spans):
                    observed = text[start:end]
                    method = "exact" if observed == phrase else "whitespace"
                    claim(identifier, start, end, method, Levenshtein.distance(phrase, observed))
                continue
        ambiguous.extend(spans)
        if spans:
            ambiguous_ids.update(identifier for _, ids in entries for identifier in ids)

    blockers = sorted(claimed + ambiguous)

    def available(left, right):
        for start, end in blockers:
            if end <= left:
                continue
            if start >= right:
                break
            if left < start:
                yield left, start
            left = max(left, end)
        if left < right:
            yield left, right

    index = _index(_words(text))
    token_spans = [match.span() for match in re.finditer(r"\S+", text)]
    starts = [start for start, _ in token_spans]
    ends = [end for _, end in token_spans]
    templates = {phrase: _numeric_template(phrase) for phrase in groups}
    proposals = []
    for phrase, ids in groups.items():
        if len(ids) != 1 or ids[0] in matches or ids[0] in ambiguous_ids:
            continue
        candidates = _fuzzy(phrase, text, index, available, starts, ends)
        if candidates:
            edits, start, end = candidates[0]
            # Small boundary variants describe the same occurrence.
            if any(other_edits <= edits + 1 and not _overlap((start, end), (a, b))
                   for other_edits, a, b in candidates[1:]):
                continue
            observed = text[start:end]
            if _supports_sibling(phrase, observed, templates) or any(
                other != phrase and Levenshtein.distance(other, observed, score_cutoff=edits) <= edits
                for other in groups
            ):
                continue
            proposals.append((start, end, ids[0], edits))
    for start, end, identifier, edits in proposals:
        if not any(other != identifier and _overlap((start, end), (a, b))
                   for a, b, other, _ in proposals):
            claim(identifier, start, end, "fuzzy", edits)

    extras = []
    previous = 0
    for start, end in sorted(claimed) + [(len(text), len(text))]:
        while previous < start and text[previous].isspace():
            previous += 1
        stop = start
        while previous < stop and text[stop - 1].isspace():
            stop -= 1
        if previous < stop:
            extras.append([previous, stop])
        previous = end
    return {
        "matches": [matches[unit["id"]] for unit in units if unit["id"] in matches],
        "unresolved": [unit["id"] for unit in units if unit["id"] not in matches],
        "extras": extras,
    }
