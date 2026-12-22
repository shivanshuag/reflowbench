"""Compare independently located inline notation with narrowly allowed typography changes."""

from collections import defaultdict
from xml.etree import ElementTree as ET

from .inline_math import BARRIER, MATHML, VARIANTS, UnsupportedMath, _Opaque
from .math_styles import StyledGlyph
from .placement_math import (
    Fraction, Script, _characters, _glyph_sequence, _linear, _native, notation_agrees,
)


ITALIC = {glyph: char for (variant, char), glyph in VARIANTS.items() if variant == "italic"}
ELLIPSES = {"…", "⋯"}


def _observed_notation(tokens):
    if any(char == BARRIER for char, _ in tokens):
        if len(tokens) == 1:
            char, roles = tokens[0]
            if isinstance(char, _Opaque) and char.node.tag == MATHML + "math" and not roles:
                return _native(char.node)
        raise UnsupportedMath
    glyphs = []
    for char, roles in tokens:
        if set(roles) - {"sub", "sup"}:
            raise UnsupportedMath
        if isinstance(char, StyledGlyph):
            char = VARIANTS.get((char.variant, char), char)
        glyphs.extend(_characters(char, roles))
    return _linear(glyphs)


def _mixed_italic(parts):
    faces = defaultdict(set)
    for char in _glyph_sequence(parts):
        if char.isalpha():
            faces[ITALIC.get(char, char)].add(char in ITALIC)
    return {char for char, variants in faces.items() if len(variants) > 1}


def _typography(parts, mixed, *, indexed=False, fold_italic=False, fold_ellipsis=False):
    result = []
    offset = 0
    while offset < len(parts):
        item = parts[offset]
        end = offset + 1
        if item == ".":
            while end < len(parts) and parts[end] == ".":
                end += 1
        chunk = parts[offset:end]
        if isinstance(item, Script):
            base, sub, sup = (
                _typography(group, mixed, indexed=within_index, fold_italic=fold_italic,
                            fold_ellipsis=fold_ellipsis)
                for group, within_index in ((item.base, bool(item.sub) or indexed),
                                            (item.sub, True), (item.sup, indexed))
            )
            result.append(Script(base, sub, sup))
        elif isinstance(item, Fraction):
            numerator, denominator = (
                _typography(group, mixed, indexed=indexed, fold_italic=fold_italic,
                            fold_ellipsis=fold_ellipsis)
                for group in (item.numerator, item.denominator)
            )
            result.append(Fraction(numerator, denominator, item.thickness))
        elif fold_italic and indexed and item in ITALIC and ITALIC[item] not in mixed:
            result.append(ITALIC[item])
        elif fold_ellipsis and (item in ELLIPSES or item == "." and len(chunk) == 3):
            neighbors = parts[max(0, offset - 1):offset] + parts[end:end + 1]
            if all(not isinstance(char, str) or char not in ELLIPSES | {"."}
                   and not char.isdecimal() for char in neighbors):
                result.append("…")
            else:
                result.extend(chunk)
        else:
            result.extend(chunk)
        offset = end
    return tuple(result)


def compare_meaning(tokens, source, strict):
    """Report notation evidence for a confirmed slot using its existing strict judgment."""
    if strict["structure"] is True:
        return {"status": "exact"}
    if not tokens:
        return {"status": "content_difference", "reason": "missing_formula"}
    try:
        expected = _native(ET.fromstring(source["mathml"]))
        observed = _observed_notation(tokens)
    except UnsupportedMath:
        if strict["structure"] is False:
            return {"status": "content_difference", "reason": "unattached_script"}
        return {"status": "unknown"}
    if not expected:
        return {"status": "unknown"}
    if notation_agrees(observed, expected):
        return {"status": "typography_variant", "variants": ["face_markup"]}
    mixed = _mixed_italic(expected) | _mixed_italic(observed)
    for changes in (("indexed_italic",), ("ellipsis",), ("indexed_italic", "ellipsis")):
        options = {"fold_italic": "indexed_italic" in changes, "fold_ellipsis": "ellipsis" in changes}
        actual, target = (_typography(parts, mixed, **options) for parts in (observed, expected))
        if notation_agrees(actual, target):
            return {"status": "typography_variant", "variants": list(changes)}
    reason = "structure_changed" if _glyph_sequence(observed) == _glyph_sequence(expected) else "tokens_changed"
    return {"status": "content_difference", "reason": reason}
