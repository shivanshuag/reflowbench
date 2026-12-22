"""Opt-in evidence for a standalone micro-sign and Greek-mu reading."""

from bisect import bisect_left
from collections import Counter
import re
import unicodedata

from .epub import _BLOCK, _hidden, _tag, _visible
from .layer_content import normalized, occurrences
from .passage_audit import _joint_claims, _licensed, _pattern, pdf_wraps
from .prose_reassessment import _LIGATURES, _SEAM, _layout, _padding_witnesses, _rules, _seam_pattern
from .reading_text import LAYOUT, OBJECTS
from .semantic_score import _href, _note, _noteref, _read


_GLYPHS = frozenset("µμ")
_ALIAS = "\x01"  # Excluded from XHTML by XML.
_WORD = re.compile(r"[^\W\d_]{2,}")
_SLOT = re.compile(r"[µμ]")
_PROTECTED = frozenset("code pre kbd samp var sub sup ruby rt rp".split())
_ROLE = frozenset({"math", "code"})
_IDENTIFIER = re.compile(
    r"\b(?:id|identifier|token|field name|variable name|filename|class name|"
    r"function name|labels?|field label|inventory field|key|password|command|operator|code|tag|url|code ?point|unicode|"
    r"micro sign|greek mu|character|glyph|letter)\b",
    re.IGNORECASE,
)
_DIRECT_ENTRY = re.compile(
    r"\b(?:type|enter|input|insert|paste|copy|press|select|spell|replace)"
    r"\s+(?:the\s+)?[\s(\"'«“‘]*$",
    re.IGNORECASE,
)
_MARKED = re.compile(r"(?:^|[-_ ])(?:math|mathml|mathjax|katex|equation|formula|code)(?:$|[-_ ])")
_HIDDEN_STYLE = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none|(?:content-)?visibility\s*:\s*(?:hidden|collapse)"
    r"|vertical-align\s*:\s*(?:sub|super)|(?:-\w+-)?user-select\s*:\s*none"
    r"|opacity\s*:\s*0(?:\.0+)?%?)(?=\s*(?:!|;|$))",
    re.IGNORECASE,
)
_CSS_COMMENTS = re.compile(r"/\*.*?\*/", re.DOTALL)
_BEFORE = frozenset(" (\"'«“‘\u2019")
_AFTER = frozenset(" ),.;!?\"'»”’")
_UNIT = re.compile(r"(?:m|g|s|l|hz|mol|pa|v|a|b|f|h|w|j|n|ohm|bar|met(?:er|re)s?|grams?|seconds?)\b", re.I)
_OPERATORS = frozenset("=<>+-*/^_|\\:[]{}#&@%`")


def _protects(node, tag):
    style = _CSS_COMMENTS.sub("", node.get("style", ""))
    return (tag in _PROTECTED or "inert" in node.attrib or node.get("aria-hidden", "").lower() == "true"
            or set(node.get("role", "").split()) & _ROLE
            or _MARKED.search(node.get("class", "").lower())
            or _HIDDEN_STYLE.search(style))


def _spine_text(root, path, targets):
    """Keep the frozen coordinates and record markup barriers at those offsets."""
    pieces, barriers = [], []
    size = 0

    def append(value):
        nonlocal size
        if value:
            pieces.append(value)
            size += len(value)

    def visit(node):
        tag = _tag(node)
        start = size
        if _hidden(node) or (_noteref(node) and _href(path, node) in targets):
            barriers.append((start, start))
            return
        if tag in OBJECTS:
            append("\ufffc")
            return
        if tag in _BLOCK:
            append(_SEAM)
        append(node.text)
        for child in node:
            visit(child)
            append(child.tail)
        if tag in _BLOCK:
            append(_SEAM)
        if _protects(node, tag):
            barriers.append((start, size))

    visit(root)
    # Only a position crossed inside the claim or a covered protected range matters.
    covered = bytearray(size)
    cuts = []
    for start, end in barriers:
        if start == end:
            cuts.append(start)
        else:
            covered[start:end] = b"\1" * (end - start)
    return "".join(pieces), covered, sorted(cuts)


def _adjacent_math_token(left, right):
    adjacent = left[-1:] + right[:1]
    if any(char.isnumeric() or char in _OPERATORS
           or unicodedata.category(char).startswith("S") for char in adjacent):
        return True
    before = re.search(r"[^\W\d_]+$", left)
    after = re.match(r"[^\W\d_]+", right)
    return any(word and len(word[0]) == 1 for word in (before, after))


def _projection(text):
    """Alias only standalone characters surrounded by ordinary prose syntax."""
    if not any(char in text for char in _GLYPHS):
        return text
    lexical = text.replace(_SEAM, " ")
    result = list(text)
    for match in _SLOT.finditer(lexical):
        at = match.start()
        before, after = lexical[:at], lexical[at + 1:]
        if ((before and before[-1] not in _BEFORE) or (after and after[0] not in _AFTER)):
            continue
        left = before.rstrip(" (,\"'«“‘’")
        right = after.lstrip(" ),.;!?\"'»”’")
        if _adjacent_math_token(left, right):
            continue
        if (re.search(r"\w(?:\(\s*|['’])$", before) or _UNIT.match(after.strip())
                or _DIRECT_ENTRY.search(before) or _IDENTIFIER.search(before[-35:] + " " + after[:35])):
            continue
        result[at] = _ALIAS
    return "".join(result)


def _blocked(coverage, span):
    doc, start, end = span
    _, protected, cuts = coverage[doc]
    cut = bisect_left(cuts, start + 1)
    return any(protected[start:end]) or (cut < len(cuts) and cuts[cut] < end)


def compatibility_candidates(epub_path, nodes, pdf_pages=(), *, original, revised):
    """Return supplementary evidence by ID, leaving both input verdicts intact.

    Reference nodes must be attested prose. Supply all prose nodes and both
    frozen per-ID verdict sets so competing claims can reserve their spans.
    Literal partial and bounded-text-damage findings require an independent
    complete match. Other known damage and existing passes are ineligible.
    """
    texts = {}
    for node in nodes:
        text = normalized(node["text"], LAYOUT)[0].strip().translate(_LIGATURES)
        if node["id"] in texts or not text or any(char in text for char in (_SEAM, _ALIAS, "\ufffc")):
            raise ValueError("Compatibility evidence needs distinct IDs and nonempty literal prose")
        texts[node["id"]] = text
    if texts.keys() != original.keys() or texts.keys() != revised.keys():
        raise ValueError("Compatibility evidence and verdict inventories differ")

    projected = {key: _projection(text) for key, text in texts.items()}
    quotas = Counter(projected.values())
    eligible = {
        key for key, text in projected.items()
        if _ALIAS in text and quotas[text] == 1 and len(_WORD.findall(text)) >= 6
        and not _GLYPHS.issubset(texts[key])
        and all(row["audit"] == "unknown" or (row["audit"] == "failed"
                                              and row.get("evidence") in {"literal-partial", "bounded-text-damage"})
                for row in (original[key], revised[key]))
    }
    if not eligible:
        return {}

    roots, _ = _read(epub_path)
    targets = {(path, element.get("id")) for path, root in roots.items()
               for element in _visible(root) if element.get("id") and _note(element)}
    coverage = [_spine_text(root, path, targets) for path, root in roots.items()]
    layouts = [_layout(raw) for raw, _, _ in coverage]
    aliased = [(_projection(value), units) for value, units in layouts]
    flat = [(value.replace(_SEAM, " "), units) for value, units in layouts]
    pages = [page.translate(_LIGATURES).replace("-\u00ad", "-") for page in pdf_pages]
    wraps, padding = pdf_wraps(pages), _padding_witnesses(pages)
    claims, supplements = {}, {}
    for key, text in texts.items():
        rules = _rules(text, wraps, padding)
        literal = set(occurrences(layouts, _seam_pattern(text, rules), boundaries=True))
        if original[key]["audit"] == "passed" or revised[key]["audit"] == "passed":
            literal.update(occurrences(flat, _pattern(text, _licensed(text, wraps)), boundaries=True))
        alternatives = set()
        if _ALIAS in projected[key]:
            alternatives.update(occurrences(aliased, _seam_pattern(projected[key], rules), boundaries=True))
        claims[key] = sorted(literal | alternatives)
        if key in eligible:
            supplements[key] = alternatives - literal

    occupied = [bytearray(len(raw)) for raw, _, _ in coverage]
    selected = _joint_claims({key: spans for key, spans in claims.items() if spans}, occupied)
    return {
        key: {"original": original[key]["audit"], "revised": revised[key]["audit"],
              "evidence": "standalone-micro-sign-greek-mu"}
        for key, span in selected.items()
        if span in supplements.get(key, ()) and not _blocked(coverage, span)
    }
