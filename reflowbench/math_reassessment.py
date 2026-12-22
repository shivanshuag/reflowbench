"""Opt-in reassessment of bounded inline math against unique prose context."""

from collections import Counter, defaultdict
from xml.etree import ElementTree as ET

from .dense_math import AXES, _components, _hits, _locations, _ranges, _source_groups, _units, _windows
from .inline_math import BARRIER, MATHML, UnsupportedMath
from .math_meaning import _observed_notation, _typography
from .math_styles import compare_styled_slot
from .placement_math import Script, _characters, _linear, _native
from .reflow_controls import compact


def _named_script(node, expected, gap):
    """A single source name can act as the base of an explicitly attached script."""
    while node.tag in {MATHML + tag for tag in ("math", "mrow", "mstyle")} and len(node) == 1:
        node = node[0]
    if (node.tag not in {MATHML + tag for tag in ("msub", "msup", "msubsup")}
            or len(expected) != 1 or not isinstance(expected[0], Script)):
        return False
    script = expected[0]
    if (node[0].tag not in {MATHML + "mi", MATHML + "mtext"}
            or len(script.base) < 2 or not all(isinstance(char, str) and char.isalpha() for char in script.base)
            or not all(isinstance(char, str) for char in script.sub + script.sup)):
        return False

    # Keep the base and the beginning of its script adjacent in the EPUB.
    # Compare explicit script roles as well as the spelling, order and case.
    if len(gap) <= len(script.base) or any(char.isspace() for char, _ in gap[:len(script.base) + 1]):
        return False
    actual = tuple(glyph for char, roles in gap for glyph in _characters(char, roles))
    intended = tuple((char, roles) for value, roles in
                     ((script.base, ()), (script.sub, ("sub",)), (script.sup, ("sup",)))
                     for char in value)
    # The customary XHTML order for simultaneous scripts can be reversed.
    split = len(script.base) + len(script.sub)
    reverse = intended[:len(script.base)] + intended[split:] + intended[len(script.base):split]
    return actual in (intended, reverse)


def _joins_word(gap):
    """Avoid credit when formula comparison would erase whitespace within a word."""
    last, separated = None, False
    for char, roles in gap:
        if char.isspace():
            separated = True
            continue
        for glyph in _characters(char, roles):
            if (separated and last and glyph[1] == last[1]
                    and glyph[0].isalnum() and last[0].isalnum()):
                return True
            last, separated = glyph, False
    return False


def _missing_set_fences(expected, observed):
    if not all(isinstance(char, str) for char in expected + observed):
        return False
    if expected.count("{") != 1 or expected.count("}") != 1 or "{" in observed or "}" in observed:
        return False
    left, right = expected.index("{"), expected.index("}")
    if right <= left + 1 or expected[right + 1:] not in ((), (",",)):
        return False
    body = expected[left + 1:right]
    if "," not in body or not all(char.isalnum() or char in {",", ".", "…", "⋯", "−", "+"} for char in body):
        return False
    flattened = expected[:left] + body + expected[right + 1:]
    return _typography(flattened, set(), fold_ellipsis=True) == _typography(
        observed, set(), fold_ellipsis=True
    )


def _classify(equation, gap, *, short_context=False, already_failed=False):
    if not gap or _joins_word(gap):
        return None
    try:
        node = ET.fromstring(equation["mathml"])
        expected = _native(node)
    except UnsupportedMath:
        return None
    if not expected:
        return None
    if not short_context:
        axes = compare_styled_slot([(char, roles) for char, roles in gap if not char.isspace()], equation)
        if axes["structure"] is True and not already_failed:
            return axes, "matching_notation"
        if BARRIER not in (char for char, _ in gap) and _named_script(node, expected, gap):
            return {"coverage": True, "structure": True}, "explicit_script_on_named_base"
        if axes == {"coverage": True, "structure": False} and not already_failed:
            return axes, "changed_notation_structure"
    if not already_failed:
        try:
            tokens = [(char, roles) for char, roles in gap if not char.isspace()]
            observed = _observed_notation(tokens)
            plain = _linear(glyph for char, roles in tokens for glyph in _characters(char, roles))
        except UnsupportedMath:
            return None
        if any(_missing_set_fences(expected, value) for value in (observed, plain)):
            return {"coverage": False, "structure": False}, "missing_set_delimiters"
    return None


def _short_contexts(groups):
    """Pair an exact outer phrase with a short internal word boundary."""
    for _, equations, left, right, pieces in groups:
        if not pieces:
            continue
        if (word := pieces[-1].strip()).isalpha() and len(word) >= 4:
            yield equations[-1], pieces[-1], right, False
        if (word := pieces[0].strip()).isalpha() and len(word) >= 4:
            yield equations[0], left, pieces[0], True


def _short_location(windows, left, right, limit, *, strong_left):
    strong, weak = (left, right) if strong_left else (right, left)
    found = []
    for index, (_, text, tokens) in enumerate(windows):
        for strong_hit in _hits(strong, text, tokens):
            if found:
                return None
            found.append((index, strong_hit))
    if not found:
        return None
    index, (start, end) = found[0]
    _, text, tokens = windows[index]
    if strong_left:
        hits = [(end, low) for low, _ in _hits(weak, text, tokens, end)
                if low - end <= limit]
    else:
        hits = [(high, start) for _, high in _hits(weak, text, tokens, max(0, start - limit - len(weak)), start)
                if start - high <= limit]
    if len(hits) == 1:
        return index, *hits[0]


def reassess_inline_math(epub, nodes, strict_slots):
    """Return per-slot alternative axes and compact evidence without changing strict scores."""
    result = {slot: {"after": row["after"].copy(), "evidence": {
        "status": "strict_pass" if row["after"]["joint"] is True else "no_decisive_evidence"
    }} for slot, row in strict_slots.items()}
    if not any(row["after"]["joint"] is not True for row in result.values()):
        return result

    groups = list(_source_groups(nodes))
    short = list(_short_contexts(groups))
    source_pairs = Counter((left.strip(), right.strip()) for _, _, left, right, _ in groups)
    source_pairs.update((left.strip(), right.strip()) for _, left, right, _ in short)
    windows = list(_windows(epub))
    candidates, claims = [], defaultdict(list)

    def find(owner, left, right, length):
        limit = max(24, 3 * length)
        location, bounded = _locations(windows, left, right, limit)
        for index, low, high in bounded:
            claims[index].append((owner, low, high))
        return location if source_pairs[left.strip(), right.strip()] == 1 else None

    for _, equations, left, right, pieces in groups:
        owner = tuple(eq["id"] for eq in equations)
        length = sum(len(compact(eq["text"])) for eq in equations) + sum(map(len, pieces))
        location = find(owner, left, right, length)
        if location is not None:
            candidates.append((equations, pieces, owner, location, False))

    for equation, left, right, strong_left in short:
        if (source_pairs[left.strip(), right.strip()] != 1
                or strict_slots[equation["id"]]["after"]["joint"] is not None or not equation.get("mathml")):
            continue
        location = _short_location(windows, left, right, max(24, 3 * len(compact(equation["text"]))),
                                   strong_left=strong_left)
        if location is not None:
            index, low, high = location
            if _classify(equation, windows[index][2][low:high], short_context=True):
                owner = (equation["id"],)
                claims[index].append((owner, low, high))
                candidates.append(([equation], (), owner, location, True))

    for equations, pieces, owner, (index, start, end), short_context in candidates:
        if any(not set(owner).intersection(other)
               and (max(start, low) < min(end, high) or (start, end) == (low, high))
               for other, low, high in claims[index]):
            continue
        _, text, tokens = windows[index]
        units, literals = _units(equations, pieces)
        ranges = _ranges(text, tokens, start, end, literals)
        if ranges is None:
            continue
        for unit, span in zip(units, ranges, strict=True):
            if span is None:
                continue
            low, high = span
            gaps = ([tokens[low:high]] if len(unit) == 1 else
                    _components(tokens[low:high], len(unit)))
            if gaps is None:
                continue
            for equation, gap in zip(unit, gaps, strict=True):
                slot = equation["id"]
                before = strict_slots[slot]["after"]
                if before["joint"] is True or result[slot]["after"] != before or not equation.get("mathml"):
                    continue
                classified = _classify(equation, gap, short_context=short_context,
                                       already_failed=before["joint"] is False)
                if classified is None:
                    continue
                axes, reason = classified
                after = {"placement": True, **axes}
                conflict = any(before[axis] is not None and before[axis] != after[axis] for axis in AXES)
                if before["placement"] is False or (conflict and reason != "explicit_script_on_named_base"):
                    continue
                after["joint"] = all(after.values())
                result[slot] = {"after": after, "evidence": {
                    "status": reason,
                    "context": "outer_phrase_and_boundary_word" if short_context else "two_prose_phrases",
                }}
    return result
