"""Audit frozen prose passages with PDF-attested discretionary wraps."""

from collections import Counter
from difflib import SequenceMatcher
import re

from .epub import _visible
from .layer_content import claim, normalized, occurrences
from .reading_text import LAYOUT, _partial, _prose, _spans
from .semantic_score import _note, _read


WRAP = re.compile(r"(?<=[^\W\d_])[-\u00ad][^\S\r\n]*(?:\r\n|\r|\n)[^\S\r\n]*(?=[^\W\d_])")
CONTEXT = 16


def pdf_wraps(pages):
    """Return full local witnesses for discretionary hyphens at PDF line ends."""
    contexts = set()
    for page in pages:
        breaks = list(WRAP.finditer(page))
        if not breaks:
            continue
        chunks, start = [], 0
        for match in breaks:
            chunks.append(page[start:match.start()])
            start = match.end()
        chunks.append(page[start:])
        flat, units = normalized("".join(chunks), LAYOUT)
        offsets = {start: index for index, (_, start, _) in enumerate(units)}
        offset = 0
        for chunk in chunks[:-1]:
            offset += len(chunk)
            position = offsets.get(offset, 0)
            if CONTEXT <= position <= len(flat) - CONTEXT:
                contexts.add((flat[position - CONTEXT:position], flat[position:position + CONTEXT]))
    return contexts


def _licensed(text, witnesses):
    matches = {}
    for left, right in witnesses:
        for hyphen, variant in (("", r"(?:[-\u00ad] ?)?"), ("-", r"- ?")):
            context = left + hyphen + right
            start = text.find(context)
            if start >= 0 and text.find(context, start + 1) < 0:
                at = start + len(left)
                matches[at] = (len(hyphen), variant)
    return matches


def _pattern(text, licenses, *, visible_hyphens=True):
    parts, start = [], 0
    for offset, (length, variant) in sorted(licenses.items()):
        if not visible_hyphens and length == 0:
            variant = r"(?:\u00ad ?)?"
        parts.extend((re.escape(text[start:offset]), variant))
        start = offset + length
    parts.append(re.escape(text[start:]))
    return re.compile(r"(?=(" + "".join(parts) + r"))")


def _joint_claims(candidates, occupied):
    """Reject ambiguous occurrences and spans shared by distinct obligations."""
    chosen = {key: spans[0] for key, spans in candidates.items() if len(spans) == 1}
    # Competing candidates with multiple alternatives can also make a span ambiguous.
    for key, span in list(chosen.items()):
        doc, start, end = span
        if any(other_doc == doc and start < other_end and other_start < end
               for other, spans in candidates.items() if key != other
               for other_doc, other_start, other_end in spans):
            del chosen[key]
    return {key: span for key, span in chosen.items() if claim(occupied, span)}


def _available(values, pattern, occupied):
    return [span for span in occurrences(values, pattern, boundaries=True)
            if not any(occupied[span[0]][span[1]:span[2]])]


def _damage(text, licenses, values, occupied):
    words = list(re.finditer(r"\S+", text))
    if len(words) < 16:
        return None
    left, right = words[4].end(), words[-5].start()

    def edge(start, end):
        local = {offset - start: rule for offset, rule in licenses.items()
                 if start < offset < end}
        return list(occurrences(values, _pattern(text[start:end], local), boundaries=True))

    heads, tails = edge(0, left), edge(right, len(text))
    if len(heads) != 1 or len(tails) != 1:
        return None
    (doc, start, head_end), (tail_doc, tail_start, end) = heads[0], tails[0]
    if doc != tail_doc or head_end >= tail_start or any(occupied[doc][start:end]):
        return None
    flat, units = values[doc]
    actual_start = next(i for i, (_, first, _) in enumerate(units) if first == start)
    actual_end = next(i for i, (_, _, last) in enumerate(units, 1) if last == end)
    observed = flat[actual_start:actual_end]
    if "\ufffc" in observed or abs(len(text) - len(observed)) > min(24, len(text) // 10):
        return None
    # Remove only license-matching wrap markers from this candidate. A damaged
    # wrap context remains unresolved. Whitespace and punctuation alone never
    # establish substantive content damage here.
    for offset, (length, variant) in reversed(sorted(licenses.items())):
        a, b = text[max(0, offset - 8):offset], text[offset + length:offset + length + 8]
        def restore(match):
            return a + text[offset:offset + length] + b
        observed = re.sub(re.escape(a) + variant + re.escape(b), restore, observed, count=1)
    if text != observed and len(text) == len(observed) and text.lower() == observed.lower():
        return (doc, start, end), "case-change"
    edits = [(i, j, k, l) for op, i, j, k, l in SequenceMatcher(
        None, text, observed, autojunk=False).get_opcodes() if op != "equal"]
    if len(edits) != 1:
        return None
    i, j, k, l = edits[0]
    if (left <= i <= j <= right and max(j - i, l - k) <= 24
            and any(char.isalnum() for char in text[i:j] + observed[k:l])):
        return (doc, start, end), "bounded-text-damage"
    return None


def audit_passages(epub_path, nodes, pdf_pages=(), *, observed_passages=None):
    """Return literal and experimental verdicts by ID for prose-only obligations.

    The caller supplies one nonempty reference text per ID and may supply
    independently extracted PDF pages. Source content stays in memory.
    """
    texts = {node["id"]: normalized(node["text"], LAYOUT)[0].strip() for node in nodes}
    if len(texts) != len(nodes) or any(not text or "\ufffc" in text for text in texts.values()):
        raise ValueError("Passage audit needs distinct IDs and nonempty literal text")
    roots, _ = _read(epub_path)
    targets = {(path, node.get("id")) for path, root in roots.items()
               for node in _visible(root) if node.get("id") and _note(node)}
    raw = ["".join(_prose(root, path, targets)) for path, root in roots.items()]
    values = [normalized(value, LAYOUT) for value in raw]
    occupied = [bytearray(len(value)) for value in raw]

    # Replay literal scoring first, with the same longest-first consumption,
    # surplus reservation and partial-evidence rules as the frozen check.
    raw_order = sorted(nodes, key=lambda node: -len(node["text"]))
    keys = sorted((node["id"] for node in raw_order), key=lambda key: -len(texts[key]))
    duplicates = {}
    for key in keys:
        duplicates.setdefault(texts[key], []).append(key)
    surplus = []
    verdicts = {key: {"literal": "unknown", "audit": "unknown"} for key in texts}
    exact_spans = {}
    for text, ids in duplicates.items():
        pending = iter(ids)
        key = next(pending, None)
        for span in _spans(values, text):
            if key is None:
                surplus.append(span)
            elif claim(occupied, span):
                exact_spans[key] = span
                verdicts[key] = {"literal": "passed", "audit": "passed", "evidence": "literal"}
                key = next(pending, None)
    for span in surplus:
        claim(occupied, span)
    partial_occupied = [value.copy() for value in occupied]
    partials = {}
    for text, ids in duplicates.items():
        missing = [key for key in ids if key not in exact_spans]
        if missing:
            span = _partial(text, values, raw, occupied, LAYOUT)
            if span is not None:
                partials[missing[0]] = span
    uses = Counter(partials.values())
    for key, span in partials.items():
        if uses[span] == 1 and claim(partial_occupied, span):
            # Repeated literal texts share a quota. The frozen score has no
            # basis for picking which source occurrence failed.
            verdicts[key]["literal"] = "failed"

    witnesses = pdf_wraps(pdf_pages)
    licenses = {key: _licensed(texts[key], witnesses) for key in keys if key not in exact_spans}
    complete = _joint_claims({
        key: _available(values, _pattern(texts[key], rules), occupied)
        for key, rules in licenses.items() if rules
    }, occupied)
    for key, (doc, start, end) in complete.items():
        wrapped = normalized(raw[doc][start:end], LAYOUT)[0]
        without_visible = _pattern(texts[key], licenses[key], visible_hyphens=False)
        match = without_visible.match(wrapped)
        evidence = ("pdf-attested-wrap" if match and match.end(1) == len(wrapped)
                    else "pdf-attested-visible-hyphen")
        verdicts[key].update(audit="passed", evidence=evidence)

    damage_candidates = {}
    for key, rules in licenses.items():
        if key not in complete and (damage := _damage(texts[key], rules, values, occupied)):
            damage_candidates[key] = damage
    damaged = _joint_claims({key: [span] for key, (span, _) in damage_candidates.items()}, occupied)
    for key in damaged:
        verdicts[key].update(audit="failed", evidence=damage_candidates[key][1])

    for key, span in partials.items():
        if (verdicts[key]["literal"] == "failed" and key not in complete and key not in damaged
                and claim(occupied, span)):
            verdicts[key].update(audit="failed", evidence="literal-partial")
    if observed_passages is not None:
        for key, (doc, start, end) in {**exact_spans, **complete}.items():
            observed_passages[key] = raw[doc][start:end]
    return verdicts
