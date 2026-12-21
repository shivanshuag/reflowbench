"""Audit complete occurrences of literal selectable editorial text."""

from collections import Counter
import re

from .epub import _BLOCK, _hidden, _tag, _visible
from .layer_content import claim, normalized, obligations, occurrences
from .semantic_score import _href, _note, _noteref, _read


LAYOUT = frozenset({"unicode-normalization", "whitespace-normalization",
                    "line-wrap-adjustment"})
OBJECTS = {"math", "svg", "table", "img", "object", "canvas", "iframe"}


def _prose(node, path, targets):
    if _hidden(node):
        return
    if _tag(node) in OBJECTS:
        yield "\ufffc"
        return
    if _noteref(node) and _href(path, node) in targets:
        return
    block = _tag(node) in _BLOCK
    if block:
        yield "\n"
    if node.text:
        yield node.text
    for child in node:
        yield from _prose(child, path, targets)
        if child.tail:
            yield child.tail
    if block:
        yield "\n"


def _spans(values, text):
    return occurrences(values, re.compile(r"(?=(" + re.escape(text) + r"))"),
                       boundaries=True)


def _anchors(text):
    words = list(re.finditer(r"\S+", text))
    # A fragment must establish the passage independently of a single word.
    length = min(5, max(3, len(words) // 3))
    if len(words) <= length:
        return ()
    head = text[:words[length - 1].end()]
    tail = text[words[-length].start():]
    return tuple(anchor for anchor in (head, tail) if len(anchor) >= 12)


def _partial(text, values, raw, occupied, policy):
    # A shared opening alone could be a different passage. Require both
    # anchors in one block or a substantial, literal truncation.
    anchors = _anchors(text)
    if len(anchors) != 2:
        return None
    candidates = {}
    for edge, anchor in enumerate(anchors):
        for document, start, end in _spans(values, anchor):
            if any(occupied[document][start:end]):
                continue
            value = raw[document]
            left = value.rfind("\n", 0, start) + 1
            right = value.find("\n", end)
            if right < 0:
                right = len(value)
            block, _ = normalized(value[left:right], policy)
            if "\ufffc" in block:
                continue
            candidates.setdefault((document, left, right, block.strip()), []).append(
                (edge, start, end))
    if len(candidates) != 1:
        return None
    (document, left, right, block), hits = next(iter(candidates.items()))
    if len(hits) == 2 and hits[0][0] == 0 and hits[1][0] == 1:
        if hits[0][2] <= hits[1][1]:
            return document, hits[0][1], hits[1][2]
    if len(hits) != 1 or len(block) * 2 < len(text):
        return None
    edge, start, end = hits[0]
    before = raw[document][:left].rstrip()
    after = raw[document][right:].lstrip()
    if edge == 0 and text.startswith(block + " ") and (
            after and not after.startswith("\ufffc")
            or not after and document == len(raw) - 1):
        return document, start, end
    if edge == 1 and text.endswith(" " + block) and (
            before and not before.endswith("\ufffc") or not before and document == 0):
        return document, start, end
    return None


def score_text(epub_path, graph, overlay):
    """Count complete text occurrences, evidenced failures and unknowns."""
    rows, exclusions, unavailable = obligations(graph, overlay["policies"])
    roots, _ = _read(epub_path)
    targets = {(path, node.get("id")) for path, root in roots.items()
               for node in _visible(root) if node.get("id") and _note(node)}
    raw = ["".join(_prose(root, path, targets)) for path, root in roots.items()]
    occupied = [bytearray(len(value)) for value in raw]
    cache = {policy: [normalized(value, policy) for value in raw]
             for policy in (LAYOUT, LAYOUT | {"soft-hyphen-removal"})}

    planned = Counter()
    for text, quota, _, licensed in rows:
        policy = LAYOUT | (licensed & {"soft-hyphen-removal"})
        text, _ = normalized(text, policy)
        if text.strip():
            planned[text.strip(), policy] += quota
        else:
            unavailable["empty_normalized_reference"] = (
                unavailable.get("empty_normalized_reference", 0) + quota)

    missing, surplus, evidence = [], [], []
    passed = 0
    for (text, policy), quota in sorted(planned.items(), key=lambda item: -len(item[0][0])):
        found = 0
        for span in _spans(cache[policy], text):
            if found == quota:
                surplus.append(span)
            elif claim(occupied, span):
                found += 1
        passed += found
        if found < quota:
            missing.append((text, policy, quota - found))

    furniture = 0
    for text in dict.fromkeys(text for text, _ in exclusions):
        if "\n" in text:
            continue
        for index, value in enumerate(raw):
            for match in re.finditer(r"(?m)^[\t ]*" + re.escape(text) + r"[\t ]*$", value):
                furniture += claim(occupied, (index, *match.span()))
    surplus_count = sum(claim(occupied, span) for span in surplus)

    # Resolve partial candidates jointly so a shared fragment cannot be used
    # as evidence for more than one obligation.
    candidates = [(_partial(text, cache[policy], raw, occupied, policy), quota)
                  for text, policy, quota in missing]
    uses = Counter(span for span, _ in candidates if span is not None)
    for span, _ in candidates:
        if span is not None and uses[span] == 1 and claim(occupied, span):
            document, start, end = span
            evidence.append({"spine_index": document, "start": start, "end": end})
    expected = sum(planned.values())
    return {"expected": expected, "passed": passed, "failed": len(evidence),
            "unknown": expected - passed - len(evidence),
            "surplus_candidates": surplus_count, "furniture_candidates": furniture,
            "unavailable_reference": sum(unavailable.values()), "evidence": evidence}
