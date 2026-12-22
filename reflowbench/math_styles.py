"""Recognize explicit XHTML bold and italic in dense inline math."""


STYLE_TAGS = {"b": "bold", "strong": "bold", "i": "italic", "em": "italic"}
STYLE_NAMES = {
    frozenset({"bold"}): "bold",
    frozenset({"italic"}): "italic",
    frozenset({"bold", "italic"}): "bold-italic",
}


class StyledGlyph(str):
    def __new__(cls, char, variant):
        glyph = super().__new__(cls, char)
        glyph.variant = variant
        return glyph


def styled_text(text, styles):
    if not styles:
        yield from text
        return
    variant = STYLE_NAMES[styles]
    for char in text:
        yield StyledGlyph(char, variant) if char.isalnum() else char


def compare_styled_slot(tokens, source):
    """Try XHTML face markup after the ordinary notation comparison."""
    from .inline_math import VARIANTS, _glyphs
    from .placement_math import _glyph_sequence, compare_slot, notation_key

    ordinary = compare_slot(tokens, source)
    if ordinary["coverage"] is True or not any(isinstance(char, StyledGlyph) for char, _ in tokens):
        return ordinary
    notation = notation_key(source["mathml"])
    if not isinstance(notation, tuple):
        return ordinary
    expected = _glyph_sequence(notation)
    glyph_counts = [sum(1 for _ in _glyphs(char, roles)) for char, roles in tokens]
    if sum(glyph_counts) != len(expected):
        return ordinary

    # Incidental emphasis is allowed on a plain source glyph. Translate only
    # where the source requires this exact mathematical alphabet at this position.
    converted = []
    offset = 0
    for (char, roles), count in zip(tokens, glyph_counts, strict=True):
        if count == 1 and isinstance(char, StyledGlyph):
            variant = VARIANTS.get((char.variant, char))
            if variant == expected[offset]:
                char = variant
        converted.append((char, roles))
        offset += count
    return compare_slot(converted, source)
