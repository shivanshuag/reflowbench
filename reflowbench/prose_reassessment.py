"""Opt-in reassessment of passages with independently witnessed layout evidence."""

from collections import defaultdict
from difflib import SequenceMatcher
import re

from .epub import _BLOCK, _hidden, _tag, _visible
from .layer_content import normalized, occurrences, word_character
from .passage_audit import _joint_claims, _licensed, _pattern, audit_passages, pdf_wraps
from .reading_text import LAYOUT, OBJECTS, _spans
from .semantic_score import _href, _note, _noteref, _read


_LIGATURES = str.maketrans({
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬆ": "st",
})
# XML excludes this character. It distinguishes blocks from whitespace inside a block.
_SEAM = "\x00"
_SPACE = "[ " + _SEAM + "]"
_PADDING = re.compile(r"(?<=\[) (?=[0-9]+ ?\])|(?<=[0-9]) (?=[\])])")
_MULTIPLIER = re.compile(r"(?<=[0-9]) ?(?=× [^\W\d_])")
_CONTEXT = 12
_WORDS = re.compile(r"\S+")


def _text(node, path, targets):
    """Yield selectable text, preserving the structural origin of separators."""
    tag = _tag(node)
    if _hidden(node):
        return
    if tag in OBJECTS:
        yield "\ufffc"
        return
    if _noteref(node) and _href(path, node) in targets:
        return
    if tag in _BLOCK:
        yield _SEAM
    yield node.text or ""
    for child in node:
        yield from _text(child, path, targets)
        yield child.tail or ""
    if tag in _BLOCK:
        yield _SEAM


def _layout(raw):
    _, units = normalized(raw.replace(_SEAM, "\n"), LAYOUT)
    expanded = []
    for char, start, end in units:
        if char == " " and _SEAM in raw[start:end]:
            char = _SEAM
        expanded.extend((part, start, end) for part in char.translate(_LIGATURES))
    return "".join(char for char, _, _ in expanded), expanded


def _padding_witnesses(pages):
    """Index local citation padding and prose quantity suffixes in the PDF."""
    witnesses = defaultdict(set)
    for page in pages:
        flat = normalized(page, LAYOUT)[0]
        slots = [(match.start(), match.end()) for pattern in (_PADDING, _MULTIPLIER)
                 for match in pattern.finditer(flat)]
        slots.sort()
        # Remove sibling padding in the context, e.g. both sides of [ 42 ].
        for start, end in reversed(slots):
            flat = flat[:start] + flat[end:]
        removed = 0
        for start, end in slots:
            position = start - removed
            removed += end - start
            if _CONTEXT <= position <= len(flat) - 2:
                witnesses[flat[position - _CONTEXT:position]].add(flat[position:position + _CONTEXT])
    return witnesses


def _rules(text, wraps, padding):
    rules = {}
    for offset, (size, _) in _licensed(text, wraps).items():
        if size:
            rules[offset] = (size, r"-" + re.escape(_SEAM) + "?")
        else:
            rules[offset] = (0, "(?:[-\u00ad]?" + re.escape(_SEAM) + "|\u00ad)?")
    for offset in range(_CONTEXT, len(text) - 1):
        tails = padding.get(text[offset - _CONTEXT:offset], ())
        if any(tail.startswith(text[offset:offset + _CONTEXT]) for tail in tails):
            rules.setdefault(offset, (0, _SPACE + "?"))
    return rules


def _seam_pattern(text, rules):
    parts, cursor = [], 0
    for offset, (size, pattern) in sorted(rules.items()):
        parts.extend((re.escape(text[cursor:offset]).replace(r"\ ", _SPACE), pattern))
        cursor = offset + size
    parts.append(re.escape(text[cursor:]).replace(r"\ ", _SPACE))
    return re.compile(r"(?=(" + "".join(parts) + r"))")


def _spacing_candidates(text, compact, raw):
    literal = re.escape(text.replace(" ", ""))
    for doc, start, end in occurrences(compact, re.compile("(?=(" + literal + "))")):
        before, after = raw[doc][start - 1:start], raw[doc][end:end + 1]
        if ((not before or not word_character(before) or not word_character(text[0]))
                and (not after or not word_character(after) or not word_character(text[-1]))):
            yield doc, start, end


def _word_spacing(text, raw):
    layout, _ = _layout(raw)
    flat = layout.replace(_SEAM, " ")
    edits = [(tag, i, j, k, l) for tag, i, j, k, l in SequenceMatcher(
        None, text, flat, autojunk=False).get_opcodes() if tag != "equal"]
    if len(edits) != 1:
        return False
    tag, i, _, k, l = edits[0]
    shape = text[i - 1:i + 1]
    return (tag == "insert" and flat[k:l] == " " and len(shape) == 2
            and shape[1].isalpha() and (shape[0].isalpha() or shape[0] == "-")
            and _SEAM not in layout[k:l])


def _interleaved(text, values, raw, words, pdf_values, wraps):
    # A long, independently attested passage and two unique exact edges anchor
    # the candidate before any approximate comparison is used.
    if len(words) < 40 or len(text) > 2000:
        return []
    heads = list(_spans(values, text[:words[4].end()]))
    tails = list(_spans(values, text[words[-5].start():]))
    if not tails and len(text) - words[-3].start() >= 18:
        tails = list(_spans(values, text[words[-3].start():]))
    if len(heads) != 1 or len(tails) != 1:
        return []
    (doc, start, head_end), (tail_doc, tail_start, end) = heads[0], tails[0]
    if doc != tail_doc or head_end >= tail_start or not 1.25 * len(text) <= end - start <= 2.5 * len(text):
        return []
    observed = normalized(raw[doc][start:end].replace(_SEAM, "\n"), LAYOUT)[0].translate(_LIGATURES)
    if "\ufffc" in observed:
        return []
    matches = list(occurrences(pdf_values, _pattern(text, _licensed(text, wraps)), boundaries=True))
    if len(matches) != 1:
        return []
    blocks = SequenceMatcher(None, text, observed, autojunk=False).get_matching_blocks()
    strong = [block for block in blocks if block.size >= 24]
    interruptions = sum(
        b.b - a.b - a.size >= 18 and b.a - a.a - a.size <= 12
        for a, b in zip(strong, strong[1:])
    )
    if interruptions >= 3 and sum(block.size for block in blocks) >= 0.93 * len(text):
        return [(doc, start, end)]
    return []


def reassess_passages(epub_path, nodes, pdf_pages=(), *, baseline=None):
    """Return opt-in verdicts keyed by passage ID, keeping the baseline intact.

    Complete matches can use PDF-attested wrap or punctuation spacing and
    common Latin ligature expansions. New damage findings require unique
    evidence of intraword spacing or interleaved text in the same spine item.
    Pass all reference passages for that EPUB to check competing claims.
    """
    pdf_pages = tuple(pdf_pages)
    if baseline is None:
        baseline = audit_passages(epub_path, nodes, pdf_pages)
    result = {key: row.copy() for key, row in baseline.items()}
    if all(row["audit"] == "passed" for row in result.values()):
        return result
    pages = [page.translate(_LIGATURES).replace("-\u00ad", "-") for page in pdf_pages]

    roots, _ = _read(epub_path)
    targets = {(path, node.get("id")) for path, root in roots.items()
               for node in _visible(root) if node.get("id") and _note(node)}
    raw = ["".join(_text(root, path, targets)) for path, root in roots.items()]
    layouts = [_layout(value) for value in raw]
    values = [(value.replace(_SEAM, " "), units) for value, units in layouts]
    compact = [(value.replace(" ", ""), [unit for unit in units if unit[0] not in {" ", _SEAM}])
               for value, units in values]
    occupied = [bytearray(len(value)) for value in raw]
    wraps = pdf_wraps(pages)
    padding = _padding_witnesses(pages)
    pdf_values = [normalized(page, LAYOUT) for page in pages]
    exact, damaged = {}, {}
    evidence = {}
    for node in nodes:
        key = node["id"]
        text = normalized(node["text"], LAYOUT)[0].strip().translate(_LIGATURES)
        rules = _rules(text, wraps, padding)
        pattern = _seam_pattern(text, rules)
        candidates = list(occurrences(layouts, pattern, boundaries=True))
        if result[key]["audit"] == "passed":
            baseline_pattern = _pattern(text, _licensed(text, wraps))
            for doc, start, end in set(candidates) | set(occurrences(values, baseline_pattern, boundaries=True)):
                occupied[doc][start:end] = b"\1" * (end - start)
        elif candidates:
            exact[key] = candidates
        elif result[key]["audit"] == "unknown":
            words = list(_WORDS.finditer(text))
            if len(words) >= 12 and len(text) <= 2000:
                spacing = list(_spacing_candidates(text, compact, raw))
                if len(spacing) == 1:
                    doc, start, end = spacing[0]
                    if _word_spacing(text, raw[doc][start:end]):
                        damaged[key] = spacing
                        evidence[key] = "intraword-spacing"
                        continue
                spans = _interleaved(text, values, raw, words, pdf_values, wraps)
                if spans:
                    damaged[key] = spans
                    evidence[key] = "interleaved-text"
    selected = _joint_claims({**exact, **damaged}, occupied)
    for key in selected:
        if key in exact:
            result[key].update(audit="passed", evidence="complete-layout-match")
        else:
            result[key].update(audit="failed", evidence=evidence[key])
    return result


def reassess_passage(epub_path, node, pdf_pages=(), *, baseline=None):
    """Reassess an isolated prose obligation."""
    key = node["id"]
    return reassess_passages(epub_path, [node], pdf_pages,
                             baseline=None if baseline is None else {key: baseline})[key]
