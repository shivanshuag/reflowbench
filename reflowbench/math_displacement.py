"""Report bounded fragment displacement evidence in independently anchored prose."""

from collections import Counter, defaultdict
import re
from xml.etree import ElementTree as ET

from .dense_math import _components, _locations, _ranges, _source_groups, _units, _windows
from .inline_math import BARRIER, UnsupportedMath, _glyphs
from .math_styles import compare_styled_slot
from .placement_math import FENCES, Fraction, Script, _native, notation_key
from .reflow_controls import compact


MAX_FRAGMENT = 12
MAX_SCRIPT_DISTANCE = 160
SCRIPT_ROLES = {("sub",), ("sup",)}


def _source_key(equation):
    if not equation.get("mathml"):
        return None
    try:
        return tuple(_notation_glyphs(_native(ET.fromstring(equation["mathml"]))))
    except (ET.ParseError, UnsupportedMath):
        return None


def _notation_glyphs(parts, roles=()):
    for part in parts:
        if isinstance(part, Script):
            yield from _notation_glyphs(part.base, roles)
            yield from _notation_glyphs(part.sub, (*roles, "sub"))
            yield from _notation_glyphs(part.sup, (*roles, "sup"))
        elif isinstance(part, Fraction):
            yield from _notation_glyphs(part.numerator, roles)
            yield "/", roles
            yield from _notation_glyphs(part.denominator, roles)
        else:
            yield part, roles


def _glyph_key(tokens):
    key = []
    for char, roles in tokens:
        # Native math is an opaque boundary for fragment claims. It can still
        # be recognized as intact by the ordinary notation comparator.
        if char == BARRIER:
            return None
        key.extend(_glyphs(char, roles))
    return tuple(key)


def _mathematical(fragment):
    return any(roles or char in {"+", "−", "=", "*", "/", "·", "×", "÷"}
               or not char.isascii() and not char.isalnum()
               for char, roles in fragment)


def _fragments(source, observed):
    """Enumerate proper contiguous removals that account for all donor loss."""
    if not source or not observed or not 0 < len(source) - len(observed) <= MAX_FRAGMENT:
        return
    size = len(source) - len(observed)
    for start in range(len(observed) + 1):
        stop = start + size
        fragment = source[start:stop]
        if _mathematical(fragment) and source[:start] + source[stop:] == observed:
            yield fragment


def _flanks(left, right, pieces):
    """Reserve three words as each outer anchor when a longer phrase is available."""
    left_words = list(re.finditer(r"[^\W\d_]+", left))
    right_words = list(re.finditer(r"[^\W\d_]+", right))
    prefix = suffix = ""
    if len(left_words) >= 4:
        cut = left_words[2].end()
        left, prefix = left[:cut], left[cut:]
    if len(right_words) >= 4:
        cut = right_words[-3].start()
        suffix, right = right[:cut], right[cut:]
    return left, right, [prefix, *pieces, suffix]


def _partition(tokens, prose):
    """Find gaps between literal pieces, requiring agreement across all placements."""
    visible = "".join(char for char, _ in tokens)
    if not visible.startswith(prose[0]) or not visible.endswith(prose[-1]):
        return None
    start, end = len(prose[0]), len(visible) - len(prose[-1])
    if start > end:
        return None
    layers = [[(0, start)]]
    for literal in prose[1:-1]:
        pattern = re.compile(f"(?=({re.escape(literal)}))")
        earliest = min(high for _, high in layers[-1])
        layer = [hit.span(1) for hit in pattern.finditer(visible, earliest, end)
                 if not any(roles or char == BARRIER for char, roles in tokens[hit.start(1):hit.end(1)])]
        if not layer:
            return None
        layers.append(layer)
    layers.append([(end, len(visible))])
    for i in range(len(layers) - 2, 0, -1):
        latest = max(low for low, _ in layers[i + 1])
        layers[i] = [(low, high) for low, high in layers[i] if high <= latest]
    if any(len(layer) != 1 for layer in layers):
        return False
    regions = [layer[0] for layer in layers]
    if any(roles or char == BARRIER for low, high in (regions[0], regions[-1])
           for char, roles in tokens[low:high]):
        return None
    return [(before[1], after[0]) for before, after in zip(regions, regions[1:])], regions


def _occurrences(key, fragment):
    if key is not None:
        size = len(fragment)
        for start in range(len(key) - size + 1):
            if key[start:start + size] == fragment:
                yield start


def _intact(tokens, equation):
    return bool(equation.get("mathml") and compare_styled_slot(tokens, equation)["structure"])


def _slot_candidates(tokens, spans, equations, source_keys):
    observed = [_glyph_key(tokens[low:high]) for low, high in spans]
    intact = [_intact(tokens[low:high], equation)
              for (low, high), equation in zip(spans, equations, strict=True)]
    for target, (other, expected) in enumerate(zip(observed, source_keys, strict=True)):
        if intact[target]:
            continue
        for fragment in set(_fragments(other, expected)):
            for donor, (source, actual) in enumerate(zip(source_keys, observed, strict=True)):
                if donor == target:
                    continue
                duplicate = intact[donor] and next(_occurrences(source, fragment), None) is not None
                if not duplicate and fragment not in _fragments(source, actual):
                    continue
                for start in _occurrences(other, fragment):
                    end = start + len(fragment)
                    if other[:start] + other[end:] == expected:
                        yield donor, target, fragment, start, duplicate


def _prose_candidates(tokens, prose, equations, source_keys):
    """Remove an observed run and require it to bridge a single intact prose piece."""
    if not any(len(piece) > 1 for piece in prose):
        return
    atoms = [_glyph_key([token]) for token in tokens]
    by_fragment = defaultdict(set)
    for donor, source in enumerate(source_keys):
        for low in range(len(source or ())):
            for high in range(low + 1, min(len(source), low + MAX_FRAGMENT) + 1):
                fragment = source[low:high]
                if _mathematical(fragment):
                    by_fragment[fragment].add(donor)
    for start, first in enumerate(atoms):
        if not first:
            continue
        fragment = ()
        for end in range(start + 1, min(len(tokens), start + MAX_FRAGMENT) + 1):
            current = atoms[end - 1]
            if not current:
                break
            fragment += current
            if fragment not in by_fragment:
                continue
            shortened = tokens[:start] + tokens[end:]
            match = _partition(shortened, prose)
            if not match:
                continue
            spans, regions = match
            # At a prose boundary the same run could belong to the adjacent
            # formula. Only interruptions with prose on both sides qualify.
            if not any(low < start < high for low, high in regions):
                continue
            for donor in sorted(by_fragment[fragment]):
                low, high = spans[donor]
                before = tokens[low:high] if high <= start else tokens[low + end - start:high + end - start]
                duplicate = _intact(before, equations[donor])
                if duplicate or fragment in _fragments(source_keys[donor], _glyph_key(before)):
                    yield donor, None, fragment, start, duplicate


def assess_math_displacement(epub_path, effective_graph):
    """Return text-free diagnostic rows without changing formula verdicts."""
    groups = []
    for anchor, equations, left, right, pieces in _source_groups(effective_graph["nodes"]):
        units, separators = _units(equations, pieces)
        groups.append((anchor, equations, left, right, separators, any(len(unit) != 1 for unit in units)))
    if not groups:
        return []

    windows = list(_windows(epub_path))
    counts = Counter((left, right) for _, _, left, right, _, _ in groups)
    shortened_counts = Counter(_flanks(left, right, pieces)[:2]
                               for _, _, left, right, pieces, _ in groups)
    source_keys_by_anchor = defaultdict(list)
    for node in effective_graph["nodes"]:
        if node["kind"] == "inline-math" and node.get("cell") is None:
            if key := _source_key(node):
                source_keys_by_anchor[node.get("anchor")].append(key)

    evidence = []
    for anchor, equations, left, right, pieces, shared_slot in groups:
        ids = [equation["id"] for equation in equations]
        row = {"anchor_id": anchor, "slot_ids": ids}
        keys = [_source_key(equation) for equation in equations]
        if shared_slot:
            evidence.append({**row, "status": "ambiguous_split"})
            continue
        if not any(key and len(key) > 1 for key in keys):
            continue
        limit = max(40, 3 * (sum(len(compact(eq["text"])) for eq in equations) + sum(map(len, pieces))))
        original, claims = _locations(windows, left, right, limit)
        if counts[left, right] > 1 or original is None and claims:
            evidence.append({**row, "status": "ambiguous_anchor"})
            continue
        if original is not None:
            index, start, end = original
            original_tokens = [(char, roles) for char, roles in windows[index][2][start:end]
                               if not char.isspace()]
            exact = _partition(original_tokens, ["", *map(compact, pieces), ""])
            if exact is False:
                evidence.append({**row, "status": "ambiguous_split"})
                continue
        else:
            exact = None

        candidates = set()
        if exact:
            spans, _ = exact
            candidates.update(_slot_candidates(original_tokens, spans, equations, keys))

        short_left, short_right, extended = _flanks(left, right, pieces)
        location, alternate = _locations(windows, short_left, short_right, limit + len(left) + len(right))
        if location is not None and shortened_counts[short_left, short_right] == 1:
            i, low, high = location
            if original is None or i == index and low <= start <= end <= high:
                tokens = [(char, roles) for char, roles in windows[i][2][low:high] if not char.isspace()]
                candidates.update(_prose_candidates(tokens, list(map(compact, extended)), equations, keys))

        if candidates:
            donors = sorted({ids[donor] for donor, _, _, _, _ in candidates})
            destinations = sorted({ids[target] for _, target, _, _, _ in candidates if target is not None})
            row.update(donor_slot_ids=donors, recipient_slot_ids=destinations,
                       candidate_count=len(candidates))
            if len(candidates) != 1:
                status = "ambiguous_fragment"
            else:
                _, target, fragment, _, duplicate = next(iter(candidates))
                frequency = sum(sum(1 for _ in _occurrences(key, fragment))
                                for key in source_keys_by_anchor[anchor])
                if frequency > 1:
                    status = "repeated_fragment"
                elif duplicate:
                    status = "duplicated_fragment"
                else:
                    status = "moved_to_prose" if target is None else "moved_across_slots"
                row["fragment_glyph_count"] = len(fragment)
            evidence.append({**row, "status": status})
            continue

        if exact:
            intact = all(_intact(original_tokens[low:high], equation)
                         for equation, (low, high) in zip(equations, spans, strict=True))
            status = "intact" if intact else "no_matching_fragment"
        else:
            status = "ambiguous_anchor" if location is None and alternate else "unresolved"
        evidence.append({**row, "status": status})
    return evidence


def _script_losses(equation, observed):
    source = _source_key(equation)
    for fragment in set(_fragments(source, observed)):
        if len(fragment) == 1 and fragment[0][0].isalnum() and fragment[0][1] in SCRIPT_ROLES:
            char, roles = fragment[0]
            yield char, roles, "exact_remainder"

    # A closing fence identifies the outer script position independently of
    # damage inside a fraction. Require the precise shell and full inventory
    # of interior glyphs, allowing the fraction bar to be absent in linear text.
    notation = notation_key(equation["mathml"])
    if not isinstance(notation, tuple) or not notation or not isinstance(notation[-1], Script):
        return
    outer = notation[-1]
    if outer.sub or len(outer.sup) != 1 or not isinstance(outer.sup[0], str) or not outer.sup[0].isalnum():
        return
    match outer.base:
        case (str(opening), Fraction(numerator, denominator, None), str(closing)) if FENCES.get(closing) == opening:
            prefix = tuple(_notation_glyphs((*notation[:-1], opening)))
            if not observed or observed[:len(prefix)] != prefix or observed[-1] != (closing, ()):
                return
            expected = Counter(char for char, _ in _notation_glyphs(numerator + denominator))
            actual = Counter(char for char, _ in observed[len(prefix):-1])
            if actual == expected or actual == expected + Counter("/"):
                if tuple(_notation_glyphs((*notation[:-1], *outer.base))) != observed:
                    yield outer.sup[0], ("sup",), "fenced_fraction_inventory"


def _role_change_destinations(windows, groups, index, low, high, glyph, roles):
    recovered = defaultdict(set)
    for window, (chapter, text, tokens) in enumerate(windows):
        for position, token in enumerate(tokens[1:-1], 1):
            if _glyph_key([token]) != ((glyph, roles),):
                continue
            before, before_roles = tokens[position - 1]
            if not before.isalpha() or before_roles or not tokens[position + 1][0].isspace():
                continue
            cleaned = tokens[:position] + tokens[position + 1:]
            edited = windows.copy()
            edited[window] = chapter, text[:position] + text[position + 1:], cleaned
            for (recipient, left, right), limit in groups:
                location, _ = _locations(edited, left, right, limit)
                if location is None:
                    continue
                found, start, end = location
                if found != window or start != position:
                    continue
                components = _components(cleaned[start:end], 1)
                if components is not None and _intact(components[0], recipient):
                    recovered[recipient["id"]].add((window, position))
    for recipient, positions in recovered.items():
        if len(positions) == 1:
            (window, position), = positions
            if window == index and (low - MAX_SCRIPT_DISTANCE <= position < low
                                    or high <= position < high + MAX_SCRIPT_DISTANCE):
                yield recipient, position


def assess_script_relocation(epub_path, effective_graph):
    """Report candidates with an independently anchored loss and a changed role in nearby prose."""
    source_counts = Counter()
    recipient_groups = defaultdict(list)
    bounded = []
    for anchor, equations, left, right, pieces in _source_groups(effective_graph["nodes"]):
        source_counts[left, right] += 1
        limit = max(40, 3 * (sum(len(compact(eq["text"])) for eq in equations) + sum(map(len, pieces))))
        bounded.append((anchor, equations, left, right, pieces, limit))
        if len(equations) == 1:
            recipient_groups[anchor].append(((equations[0], left, right), limit))
    if not recipient_groups:
        return []
    windows = list(_windows(epub_path))
    script_counts = defaultdict(Counter)
    for equation in effective_graph["nodes"]:
        if equation["kind"] == "inline-math" and equation.get("cell") is None:
            script_counts[equation.get("anchor")].update(pair for pair in _source_key(equation) or ()
                                                         if pair[1] in SCRIPT_ROLES)
    candidates = defaultdict(list)
    for anchor, equations, left, right, pieces, limit in bounded:
        if source_counts[left, right] != 1 or not recipient_groups[anchor]:
            continue
        location, _ = _locations(windows, left, right, limit)
        if location is None:
            continue
        index, start, end = location
        _, text, tokens = windows[index]
        units, literals = _units(equations, pieces)
        ranges = _ranges(text, tokens, start, end, literals)
        if ranges is None:
            continue
        for unit, span in zip(units, ranges, strict=True):
            if len(unit) != 1 or span is None or not unit[0].get("mathml"):
                continue
            donor = unit[0]
            low, high = span
            observed = _glyph_key(tokens[low:high])
            if not observed or _intact(tokens[low:high], donor):
                continue
            for char, roles, basis in _script_losses(donor, observed):
                if script_counts[anchor][char, roles] != 1:
                    continue
                other_roles, = SCRIPT_ROLES - {roles}
                recipients = [group for group in recipient_groups[anchor] if source_counts[group[0][1:]] == 1
                              and group[0][0] is not donor
                              and abs(group[0][0]["offset"] - donor["offset"]) <= MAX_SCRIPT_DISTANCE]
                for recipient, position in _role_change_destinations(windows, recipients, index, low, high,
                                                                      char, other_roles):
                    candidates[anchor].append((donor["id"], recipient, roles[0], other_roles[0], basis, position))
    rows = []
    for anchor, matches in candidates.items():
        matches = set(matches)
        row = {"anchor_id": anchor, "candidate_count": len(matches),
               "donor_slot_ids": sorted({donor for donor, *_ in matches}),
               "neighbor_slot_ids": sorted({recipient for _, recipient, *_ in matches})}
        if len(matches) == 1:
            _, _, source_role, observed_role, basis, _ = next(iter(matches))
            row.update(status="candidate_role_change", source_role=source_role, observed_role=observed_role,
                       donor_evidence=basis)
        else:
            row["status"] = "ambiguous_role_change"
        rows.append(row)
    return rows
