"""Bounded notation comparison for inline equations located by an effective graph."""

from dataclasses import dataclass
from itertools import groupby
import re
from xml.etree import ElementTree as ET

from .epub import _tag
from .inline_math import BARRIER, MATHML, VARIANTS, UnsupportedMath, _Opaque, _glyphs
from .math_quality import _tree


FENCES = {")": "(", "]": "[", "}": "{"}
SCRIPT_TAGS = {"msub": ("sub",), "msup": ("sup",), "msubsup": ("sub", "sup")}
# Symbols that can be printed as function identifiers despite their Unicode category.
SYMBOLIC_CALLEES = {"∅"}


@dataclass(frozen=True)
class Script:
    base: tuple
    sub: tuple = ()
    sup: tuple = ()


@dataclass(frozen=True)
class Fraction:
    numerator: tuple
    denominator: tuple
    thickness: str | None


def _characters(text, roles=()):
    return _glyphs(text, roles)


def _base_start(parts):
    """Find the ordinary base immediately preceding the script in linear text."""
    original = len(parts) - 1
    start = original
    last = parts[start]
    if isinstance(last, str) and last in FENCES:
        stack = [FENCES[last]]
        while start > 0 and stack:
            start -= 1
            part = parts[start]
            if isinstance(part, str) and part in FENCES:
                stack.append(FENCES[part])
            elif part == stack[-1]:
                stack.pop()
        if stack:
            return original
        # A call with a single identifier can carry a script outside its fence.
        if last == ")" and start > 0 and isinstance(parts[start - 1], str):
            if parts[start - 1].isalpha() or parts[start - 1] in SYMBOLIC_CALLEES:
                start -= 1
    elif isinstance(last, str) and last.isdecimal():
        while start > 0 and isinstance(parts[start - 1], str):
            previous = parts[start - 1]
            if not (previous.isdecimal() or previous == "." and start > 1
                    and isinstance(parts[start - 2], str) and parts[start - 2].isdecimal()):
                break
            start -= 1
    return start


def _linear(glyphs):
    parts = []
    for role, group in groupby(glyphs, key=lambda item: item[1][:1]):
        run = [(char, roles[1:]) for char, roles in group]
        if not role:
            parts.extend(char for char, _ in run)
            continue
        if not parts:
            raise UnsupportedMath
        value = _linear(run)
        sub = role == ("sub",)
        last = parts[-1]
        if isinstance(last, Script) and not (last.sub if sub else last.sup):
            parts[-1] = Script(last.base, value if sub else last.sub, last.sup if sub else value)
        else:
            start = _base_start(parts)
            parts[start:] = [Script(tuple(parts[start:]), value if sub else (), () if sub else value)]
    return tuple(parts)


def _native(node, variant="normal"):
    if not node.tag.startswith(MATHML) or "hidden" in node.attrib:
        raise UnsupportedMath
    tag = _tag(node)
    variant = node.get("mathvariant", variant)
    if tag in {"mi", "mn", "mo", "mtext"} and not len(node):
        value = node.text or ""
        if variant != "normal":
            try:
                value = "".join(VARIANTS[variant, char] if char.isalnum() else char for char in value)
            except KeyError as exc:
                raise UnsupportedMath from exc
        return _linear(_characters(value))
    if (node.text or "").strip() or any((child.tail or "").strip() for child in node):
        raise UnsupportedMath
    if tag == "mspace" and not len(node):
        return ()
    if tag == "semantics" and len(node) and all(
        child.tag in {MATHML + "annotation", MATHML + "annotation-xml"} for child in list(node)[1:]
    ):
        return _native(node[0], variant)
    if tag == "mtable" and len(node) == 1 and node[0].tag == MATHML + "mtr" and len(node[0]) == 1:
        cell = node[0][0]
        if cell.tag == MATHML + "mtd" and not node[0].attrib and not (node[0].text or "").strip() and not (cell.tail or "").strip():
            return _native(cell, variant)
    parts = [_native(child, variant) for child in node]
    if tag in {"math", "mrow", "mstyle", "mtd"}:
        return tuple(part for group in parts for part in group)
    if tag == "mfrac" and len(parts) == 2 and all(parts):
        return (Fraction(*parts, node.get("linethickness")),)
    roles = SCRIPT_TAGS.get(tag)
    if roles and len(parts) == len(roles) + 1 and all(parts):
        return (Script(parts[0], **dict(zip(roles, parts[1:]))),)
    raise UnsupportedMath


def _glyph_sequence(parts):
    result = []
    for part in parts:
        if isinstance(part, Script):
            result.extend(_glyph_sequence(part.base + part.sub + part.sup))
        elif isinstance(part, Fraction):
            result.extend((*_glyph_sequence(part.numerator), "/", *_glyph_sequence(part.denominator)))
        else:
            result.append(part)
    return tuple(result)


def _atomic(parts):
    if len(parts) == 1:
        part = parts[0]
        if isinstance(part, str):
            return part.isalnum()
        return isinstance(part, Script) and _atomic(part.base)
    return bool(parts) and all(isinstance(part, str) and part.isdecimal() for part in parts)


def _differential_quotient(numerator, denominator):
    """Identify a bare derivative operator with matching explicit orders."""
    match numerator, denominator:
        case ((Script((marker,), (), (order,)),),
              (denominator_marker, Script((variable,), (), (denominator_order,)))):
            return (marker in {"d", "∂"} and marker == denominator_marker
                    and isinstance(variable, str) and variable.isalpha()
                    and isinstance(order, str) and order.isalnum()
                    and order == denominator_order)
        case _:
            return False


def _linear_fractions(parts, *, derivative_slash=False, named_numerator_at=None):
    """Spell a fraction with slash and explicit fences around compound operands."""
    converted = []
    for i, part in enumerate(parts):
        if isinstance(part, Fraction) and part.thickness is None:
            numerator = _linear_fractions(part.numerator, derivative_slash=derivative_slash)
            denominator = _linear_fractions(part.denominator, derivative_slash=derivative_slash)
            neighbors = parts[max(0, i - 1):i] + parts[i + 1:i + 2]
            differential = (derivative_slash and "/" not in neighbors
                            and _differential_quotient(part.numerator, part.denominator))
            bare_numerator = differential or i == named_numerator_at or _atomic(part.numerator)
            left = numerator if bare_numerator else ("(", *numerator, ")")
            right = denominator if differential or _atomic(part.denominator) else ("(", *denominator, ")")
            if any(not isinstance(neighbor, str) or neighbor.isalnum() or neighbor in ".("
                   or neighbor in FENCES for neighbor in neighbors):
                converted.extend(("(", *left, "/", *right, ")"))
            else:
                converted.extend((*left, "/", *right))
        elif isinstance(part, Script):
            converted.append(Script(*(
                _linear_fractions(group, derivative_slash=derivative_slash)
                for group in (part.base, part.sub, part.sup)
            )))
        else:
            converted.append(part)
    return tuple(converted)


def _minus(parts):
    """Translate an observed en dash only when checking against source minus."""
    converted = []
    for part in parts:
        if isinstance(part, Script):
            part = Script(_minus(part.base), _minus(part.sub), _minus(part.sup))
        elif isinstance(part, Fraction):
            part = Fraction(_minus(part.numerator), _minus(part.denominator), part.thickness)
        elif part == "–":
            part = "−"
        converted.append(part)
    return tuple(converted)


def notation_key(markup):
    """Return a hashable normalized key for checking equivalent source obligations."""
    node = ET.fromstring(markup)
    try:
        return _native(node)
    except UnsupportedMath:
        for child in node.iter():
            child.attrib.pop("id", None)
        return ET.tostring(node)


def notation_agrees(observed, expected):
    return bool(expected) and any(
        variant == expected or variant == _linear_fractions(expected)
        or variant == _linear_fractions(expected, derivative_slash=True)
        or expected == _linear_fractions(variant)
        for variant in (observed, _minus(observed))
    )


def compare_slot(tokens, source):
    """Return coverage and structure for one independently located equation slot."""
    if not tokens:
        return {"coverage": False, "structure": False}
    expected_node = ET.fromstring(source["mathml"])
    if any(char == BARRIER for char, _ in tokens):
        char, roles = tokens[0]
        if (len(tokens) != 1 or roles or not isinstance(char, _Opaque)
            or char.node.tag != MATHML + "math"):
            return {"coverage": None, "structure": None}
        observed_node = char.node
        try:
            observed = _native(observed_node)
        except UnsupportedMath:
            if _tree(observed_node) == _tree(expected_node):
                return {"coverage": True, "structure": True}
            return {"coverage": None, "structure": None}
    else:
        try:
            observed = _linear(glyph for char, roles in tokens for glyph in _characters(char, roles))
        except UnsupportedMath:
            return {"coverage": None, "structure": False}
    try:
        expected = _native(expected_node)
    except UnsupportedMath:
        return {"coverage": None, "structure": None}
    variants = (observed, _minus(observed))
    structure = notation_agrees(observed, expected)
    coverage = structure or (bool(expected) and any(
        _glyph_sequence(variant) == _glyph_sequence(expected) for variant in variants
    ))
    return {"coverage": coverage, "structure": structure}


def _balanced_fences(parts):
    opened = []
    for part in parts:
        if isinstance(part, Script):
            if not all(map(_balanced_fences, (part.base, part.sub, part.sup))):
                return False
        elif isinstance(part, Fraction):
            if not _balanced_fences(part.numerator) or not _balanced_fences(part.denominator):
                return False
        elif part in FENCES.values():
            opened.append(part)
        elif part in FENCES and (not opened or opened.pop() != FENCES[part]):
            return False
    return not opened


def matches_experimental_notation(tokens, source, *, named_numerator=None, conditional_bar_at=None):
    """Check an alternate spelling using a manually reviewed source annotation.

    The annotation names a top-level item in notation_key(source["mathml"]).
    named_numerator is a pair of the fraction's index and its numerator name.
    conditional_bar_at is the index of a conditional bar in a simple call.
    """
    if named_numerator is None and conditional_bar_at is None:
        return False
    tokens = tuple(tokens)
    if any(char == BARRIER or any(role not in {"sub", "sup"} for role in roles)
           for char, roles in tokens):
        return False
    try:
        expected = _native(ET.fromstring(source["mathml"]))
        observed = _linear(glyph for char, roles in tokens for glyph in _characters(char, roles))
    except UnsupportedMath:
        return False

    raw = "".join(char for char, _ in tokens)
    if conditional_bar_at is not None:
        if (type(conditional_bar_at) is not int or not 0 <= conditional_bar_at < len(expected)
            or expected[conditional_bar_at] != "|"
            or not all(isinstance(part, str) and len(part) == 1 for part in expected)
            or named_numerator is not None):
            return False
        call = re.fullmatch(r"([^\W\d_]+)\(([^\W\d_]+)\|([^\W\d_]+)\)", "".join(expected))
        if not call:
            return False
        alternative = (*expected[:conditional_bar_at], "∣", *expected[conditional_bar_at + 1:])
        callee, given, condition = map(re.escape, call.groups())
        return observed == alternative and bool(re.fullmatch(
            rf"\s*{callee}\s*\(\s*{given}\s*∣\s*{condition}\s*\)\s*", raw
        ))

    if not isinstance(named_numerator, (tuple, list)) or len(named_numerator) != 2:
        return False
    index, name = named_numerator
    if (type(index) is not int or not 0 <= index < len(expected)
        or not isinstance(name, str) or not name.isalpha() or len(name) < 2):
        return False
    fraction = expected[index]
    neighbors = expected[max(0, index - 1):index] + expected[index + 1:index + 2]
    if (not isinstance(fraction, Fraction) or fraction.thickness is not None
        or fraction.numerator != tuple(name) or "/" in neighbors or not _balanced_fences(expected)):
        return False
    return (observed == _linear_fractions(expected, named_numerator_at=index)
            and raw.count(name) == "".join(_glyph_sequence(observed)).count(name))
