"""Experimental assessment of neighboring inline formulas in exact prose windows."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from functools import lru_cache
import re
import unicodedata

from .inline_math import BARRIER, MATHML, SUB, SUP, _Opaque, _epub_bodies
from .math_meaning import compare_meaning
from .math_styles import compare_styled_slot
from .reflow_controls import _phrase, _prose_pieces, _prose_runs, _prose_window, _wrapped_piece, compact, interval


AXES = ("placement", "coverage", "structure")
SCRIPT_CHARACTERS = {
    (plain, (role,)): scripted
    for role, spellings in (("sub", SUB), ("sup", SUP))
    for scripted, plain in spellings.items()
}


def _unknown(verdict):
    values = [verdict[axis] for axis in AXES]
    return None in values and False not in values


def _normalize(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text))


def _source_groups(nodes):
    anchors = {node["id"]: node for node in nodes if node["kind"] == "paragraph"}
    formulas = defaultdict(list)
    for node in nodes:
        if (node["kind"] == "inline-math" and node.get("anchor") in anchors
                and node.get("cell") is None and {"offset", "end"} <= node.keys()):
            formulas[node["anchor"]].append(node)
    for anchor_id, equations in formulas.items():
        equations.sort(key=interval)
        title = anchors[anchor_id]["text"]
        spans = [point for equation in equations for point in interval(equation)]
        if spans != sorted(spans) or spans[0] < 0 or spans[-1] > len(title):
            continue
        pieces = _prose_pieces(title, equations, normalize=_normalize)
        i = 0
        for j in range(1, len(pieces)):
            if not (right := _phrase(pieces[j], left=False)):
                continue
            if left := _phrase(pieces[i], left=True):
                yield anchor_id, equations[i:j], left, right, pieces[i + 1:j]
            i = j


@lru_cache(maxsize=256)
def _pattern(literal):
    stripped = literal.strip()
    pattern = _wrapped_piece(stripped).pattern
    if stripped[0].isalnum() and stripped[0] not in SUP and stripped[0] not in SUB:
        pattern = r"(?<!\w)" + pattern
    if stripped[-1].isalnum() and stripped[-1] not in SUP and stripped[-1] not in SUB:
        pattern += r"(?!\w)"
    # A source hyphen can fall directly at a physical line boundary.
    pattern = pattern.replace(r"\-", r"\-\n?")
    return re.compile(f"(?=({pattern}))")


def _hits(literal, text, tokens, start=0, end=None):
    end = len(text) if end is None else end
    for hit in _pattern(literal).finditer(text, start):
        low, high = hit.span(1)
        if low >= end or high > end:
            break
        if any(roles and (char, roles) not in SCRIPT_CHARACTERS for char, roles in tokens[low:high]):
            continue
        if literal.startswith(" ") and low and not text[low - 1].isspace():
            continue
        if literal.endswith(" ") and high < len(text) and not text[high].isspace():
            continue
        yield low, high


def _windows(epub_path):
    for chapter, body in _epub_bodies(epub_path):
        for run in _prose_runs(body, strict=True):
            text, tokens, breaks = _prose_window(run, styled=True)
            for position in breaks:
                if text[position:position + 1] == " ":
                    tokens[position] = ("\n", ())
            text = "".join(SCRIPT_CHARACTERS.get((char, roles), char) for char, roles in tokens)
            yield chapter, text, tokens


def _locations(windows, left, right, limit):
    """Keep bounded claims while detecting duplicate context at any distance."""
    claims, location, multiple = [], None, False
    for index, (_, text, tokens) in enumerate(windows):
        starts = sorted({end for _, end in _hits(left, text, tokens)})
        if not starts:
            continue
        ends = sorted({start for start, _ in _hits(right, text, tokens)})
        first = bisect_left(ends, starts[0])
        if first < len(ends):
            multiple |= (location is not None or first != len(ends) - 1
                         or len(starts) > 1 and starts[1] <= ends[-1])
            location = index, starts[0], ends[first]
            for start in starts:
                low = bisect_left(ends, start)
                high = bisect_right(ends, start + limit)
                if low < high:
                    claims.append((index, start, ends[high - 1]))
    if multiple or location is not None and location[2] - location[1] > limit:
        location = None
    return location, claims


def _units(equations, pieces):
    """Group formulas separated by whitespace into one unit until a literal boundary."""
    units, literals, start = [], [], 0
    for i, piece in enumerate(pieces, 1):
        if piece.strip():
            units.append(equations[start:i])
            literals.append(piece)
            start = i
    units.append(equations[start:])
    return units, literals


def _ranges(text, tokens, start, end, literals):
    """Find formula ranges supported by every ordered placement of internal literals."""
    layers = [[(start, start)]]
    for literal in literals:
        earliest = min(high for _, high in layers[-1])
        layer = list(_hits(literal, text, tokens, earliest, end))
        if not layer:
            return None
        layers.append(layer)
    layers.append([(end, end)])
    # Remove hits that cannot lead to the end. Each layer was built only from
    # hits reachable from the start, so all retained edges are on full paths.
    for i in range(len(layers) - 2, 0, -1):
        latest = max(low for low, _ in layers[i + 1])
        layers[i] = [(low, high) for low, high in layers[i] if high <= latest]
    ranges = []
    for before, after in zip(layers, layers[1:]):
        possible = set()
        for _, raw_low in before:
            for high, _ in after:
                low = raw_low
                if low <= high:
                    while low < high and text[low].isspace():
                        low += 1
                    while high > low and text[high - 1].isspace():
                        high -= 1
                    possible.add((low, high))
                    if len(possible) > 1:
                        break
            if len(possible) > 1:
                break
        ranges.append(next(iter(possible)) if len(possible) == 1 else None)
    return ranges


def _native(char):
    return isinstance(char, _Opaque) and char.node.tag == MATHML + "math"


def _components(tokens, count):
    gap = [(char, roles) for char, roles in tokens if not char.isspace()]
    if count > 1:
        # A native math element is an indivisible and explicit occurrence.
        if len(gap) == count and all(_native(char) and not roles for char, roles in gap):
            return [[token] for token in gap]
        return None
    if any(char == BARRIER for char, _ in gap) and not (
            len(gap) == 1 and _native(gap[0][0]) and not gap[0][1]):
        return None
    return [gap]


def assess_dense_math(epub_path, effective_graph, baseline_scores, *, meaning_diagnostics=False):
    """Return new verdicts and location evidence without mutating baseline scores."""
    groups = list(_source_groups(effective_graph["nodes"]))
    eligible = {slot for slot, verdict in baseline_scores.items() if _unknown(verdict)}
    if not any(len(eqs) > 1 and any(eq["id"] in eligible for eq in eqs)
               for _, eqs, _, _, _ in groups):
        return {"slots": {}, "groups": []}

    source_counts = Counter((left, right) for _, _, left, right, _ in groups)
    windows = list(_windows(epub_path))
    claims = defaultdict(list)
    locations = []
    for i, (_, equations, left, right, pieces) in enumerate(groups):
        length = sum(len(compact(eq["text"])) for eq in equations) + sum(map(len, pieces))
        location, bounded_claims = _locations(windows, left, right, max(24, 3 * length))
        for index, start, end in bounded_claims:
            claims[index].append((i, start, end))
        locations.append(location)

    slots, evidence = {}, []
    for i, ((anchor, equations, left, right, pieces), location) in enumerate(zip(groups, locations)):
        ids = [eq["id"] for eq in equations]
        if (len(ids) < 2 or not eligible.intersection(ids) or location is None
                or source_counts[left, right] != 1):
            continue
        index, start, end = location
        if any(owner != i and (max(start, low) < min(end, high) or (start, end) == (low, high))
               for owner, low, high in claims[index]):
            continue
        chapter, text, tokens = windows[index]
        row = {"anchor_id": anchor, "slot_ids": ids, "chapter": chapter,
               "left_prose": left, "right_prose": right, "observed": text[start:end],
               "status": "unresolved_split", "resolved_slot_ids": []}
        evidence.append(row)
        units, literals = _units(equations, pieces)
        ranges = _ranges(text, tokens, start, end, literals)
        if ranges is None or any(char == BARRIER and not _native(char) for char, _ in tokens[start:end]):
            continue
        row["status"] = "unique_split"
        for unit, span in zip(units, ranges, strict=True):
            components = None if span is None else _components(tokens[span[0]:span[1]], len(unit))
            if components is None:
                row["status"] = "ambiguous_split"
                continue
            for equation, gap in zip(unit, components, strict=True):
                slot = equation["id"]
                if slot not in eligible or not equation.get("mathml"):
                    continue
                verdict = {"placement": bool(gap), **compare_styled_slot(gap, equation)}
                baseline = baseline_scores[slot]
                if not _unknown(verdict) and all(baseline[axis] is None or baseline[axis] == verdict[axis]
                                                 for axis in AXES):
                    slots[slot] = verdict
                    if meaning_diagnostics:
                        verdict["meaning"] = compare_meaning(gap, equation, verdict)
                    row["resolved_slot_ids"].append(slot)
    return {"slots": slots, "groups": evidence}
