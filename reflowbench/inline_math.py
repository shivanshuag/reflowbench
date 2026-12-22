"""Compare bounded inline JATS MathML with selectable EPUB spine text."""

import argparse
import json
import re
import unicodedata as ud
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from .epub import _BLOCK, _hidden, _tag, _target
from .math_styles import STYLE_TAGS, styled_text


MATHML = "{http://www.w3.org/1998/Math/MathML}"
BARRIER = "\ufffc"
SCRIPT_TAGS = {"sup", "sub"}
SOURCE_SKIP = {"disp-formula", "fig", "table-wrap", "supplementary-material"}
EPUB_REPLACEMENTS = {"math", "img", "image", "svg", "object", "iframe", "video",
                     "audio", "canvas", "ruby", "br"}
SUB = dict(zip("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓᵦᵧᵨᵩᵪ",
               "0123456789+−=()aehijklmnoprstuvxβγρφχ", strict=True))
SUP = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾", "0123456789+−=()", strict=True))
FRACTIONS = {char: ud.normalize("NFKC", char).replace("⁄", "/")
             for char in "¼½¾⅐⅑⅒⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞"}
SUP.update({ch: ud.normalize("NFKC", ch) for ch in
            "ᴬᴮᴰᴱᴳᴴᴵᴶᴷᴸᴹᴺᴼᴾᴿᵀᵁⱽᵂᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ"})
VARIANTS = {}
for glyph in map(chr, range(0x1D400, 0x1D800)):
    name = ud.name(glyph, "")
    if name.startswith("MATHEMATICAL "):
        variant = re.split(r" (?:CAPITAL|SMALL|DIGIT|NABLA|PARTIAL|EPSILON|THETA|KAPPA|PHI|RHO|PI)\b",
                           name.removeprefix("MATHEMATICAL "), maxsplit=1)[0]
        VARIANTS[variant.lower().replace(" ", "-"), ud.normalize("NFKC", glyph)] = glyph
for variant, glyphs in {
    "double-struck": "ℂℍℕℙℚℝℤ",
    "script": "ℬℰℱℋℐℒℳℛℯℊℴ",
    "fraktur": "ℭℌℑℜℨ",
    "italic": "ℎ",
}.items():
    for glyph in glyphs:
        VARIANTS[variant, ud.normalize("NFKC", glyph)] = glyph


class UnsupportedMath(ValueError):
    """A representation the diagnostic cannot compare conservatively."""


def _glyphs(text, roles=(), *, strict=False):
    for char in ud.normalize("NFC", text):
        if char in SUP:
            yield SUP[char], (*roles, "sup")
        elif char in SUB:
            yield SUB[char], (*roles, "sub")
        elif not strict and char in FRACTIONS:
            yield from ((glyph, roles) for glyph in FRACTIONS[char])
        elif not char.isspace():
            # Hyphen-minus substitutes for minus in linear mathematics.
            yield (char if strict else {"-": "−", "⁄": "/", "∕": "/"}.get(char, char)), roles


def _math(node, variant="normal", *, strict=False):
    if not node.tag.startswith(MATHML):
        raise UnsupportedMath
    tag = _tag(node)
    variant = node.get("mathvariant", variant)
    if tag in {"mi", "mn", "mo", "mtext"} and not len(node):
        value = node.text or ""
        if variant != "normal":
            try:
                value = "".join(VARIANTS[variant, ch] if ch.isalnum() else ch for ch in value)
            except KeyError as exc:
                raise UnsupportedMath from exc
        return list(_glyphs(value, strict=strict))
    if tag == "mspace" and not len(node):
        return []
    if tag == "semantics" and len(node) and all(
        _tag(child) in {"annotation", "annotation-xml"} for child in list(node)[1:]
    ):
        return _math(node[0], variant, strict=strict)
    if tag not in {"math", "mrow", "mstyle", "msub", "msup", "msubsup", "mfrac"}:
        raise UnsupportedMath
    if (node.text or "").strip() or any((child.tail or "").strip() for child in node):
        raise UnsupportedMath
    parts = [_math(child, variant, strict=strict) for child in node]
    if tag in {"math", "mrow", "mstyle"}:
        return [glyph for part in parts for glyph in part]
    if tag == "mfrac":
        if (strict or "linethickness" in node.attrib
            or len(parts) != 2
            or any(len(part) != 1 or part[0][1] or not part[0][0].isalnum() for part in parts)):
            raise UnsupportedMath
        return [*parts[0], ("/", ()), *parts[1]]
    scripts = {"msub": ("sub",), "msup": ("sup",), "msubsup": ("sub", "sup")}[tag]
    if (len(parts) != 1 + len(scripts)
        or len(parts[0]) != 1 or parts[0][0][1]
        or any(not part or any(roles for _, roles in part) for part in parts[1:])):
        raise UnsupportedMath
    return parts[0] + [(char, (script,)) for script, part in zip(scripts, parts[1:])
                       for char, _ in part]


class _Opaque(str):
    def __new__(cls, node):
        gap = super().__new__(cls, BARRIER)
        gap.node = node
        return gap


def _stream(node, *, source=False, root=True, roles=(), identify=False, styles=None):
    """Yield characters with script roles, opaque gaps or JATS formula nodes."""
    tag = _tag(node)
    if source and tag == "inline-formula":
        yield node, ()
        return
    if ((source and tag in SOURCE_SKIP)
        or (not source and (tag in EPUB_REPLACEMENTS or _hidden(node)))
        or (not root and tag in _BLOCK)):
        yield (_Opaque(node) if identify and tag in EPUB_REPLACEMENTS
               and "hidden" not in node.attrib else BARRIER), ()
        return
    if tag in SCRIPT_TAGS:
        roles = (*roles, tag)
    if styles is not None and tag in STYLE_TAGS:
        styles = styles | {STYLE_TAGS[tag]}
    text = ud.normalize("NFC", node.text or "")
    for char in styled_text(text, styles):
        yield char, roles
    for child in node:
        yield from _stream(child, source=source, root=False, roles=roles, identify=identify, styles=styles)
        tail = ud.normalize("NFC", child.tail or "")
        for char in styled_text(tail, styles):
            yield char, roles


def _compact(stream):
    result = []
    for char, roles in stream:
        if isinstance(char, str) and char.isspace():
            if result and result[-1][0] != " ":
                result.append((" ", ()))
        else:
            result.append((char, roles))
    return result


def _epub_bodies(path):
    with ZipFile(path) as archive:
        container = ET.fromstring(archive.read("META-INF/container.xml"))
        opf = container.find(".//{*}rootfile").attrib["full-path"]
        root = ET.fromstring(archive.read(opf))
        manifest = {item.attrib["id"]: item for item in root.findall("./{*}manifest/{*}item")}
        for ref in root.findall("./{*}spine/{*}itemref"):
            item = manifest[ref.attrib["idref"]]
            if (item.get("media-type") != "application/xhtml+xml"
                or "nav" in item.get("properties", "").split()
                or ref.get("linear") == "no"):
                continue
            target = _target(opf, item.attrib["href"])
            if target is None:
                continue
            chapter, _ = target
            body = ET.fromstring(archive.read(chapter)).find("{*}body")
            if body is not None:
                yield chapter, body


def _epub_blocks(path, *, identify=False):
    for chapter, body in _epub_bodies(path):
        yield from _blocks(body, chapter, identify=identify)


def _blocks(node, chapter, *, identify=False):
    if _hidden(node) or _tag(node) in EPUB_REPLACEMENTS:
        return
    if _tag(node) in _BLOCK:
        tokens = _compact(_stream(node, identify=identify))
        if any(char not in {BARRIER, " "} for char, _ in tokens):
            yield chapter, tokens, "".join(char for char, _ in tokens)
    for child in node:
        yield from _blocks(child, chapter, identify=identify)


def _anchor(tokens, *, left):
    # Only ordinary baseline prose immediately adjacent to the formula is eligible.
    chars = []
    for char, roles in reversed(tokens) if left else tokens:
        if not isinstance(char, str) or char == BARRIER or roles:
            break
        chars.append(char)
    prose = "".join(reversed(chars) if left else chars).strip()
    words = list(re.finditer(r"[^\W\d_]+", prose))
    if sum(len(word[0]) >= 2 for word in words) < 2:
        return None
    if len(words) > 7:
        prose = prose[words[-7].start():] if left else prose[:words[6].end()]
    return prose


def _hits(anchor, blocks):
    pattern = re.compile(
        (r"(?<!\w)" if anchor[0].isalnum() else "") + re.escape(anchor)
        + (r"(?!\w)" if anchor[-1].isalnum() else "")
    )
    return [(index, hit.start(), hit.end()) for index, (_, tokens, text) in enumerate(blocks)
            for hit in pattern.finditer(text)
            if all(not roles for _, roles in tokens[hit.start():hit.end()])]


def _notation(glyphs):
    result = []
    previous = ()
    for char, roles in glyphs:
        if roles != previous:
            result.append("}" * len(previous))
            result.extend("^{" if role == "sup" else "_{" for role in roles)
        result.append(char)
        previous = roles
    return "".join(result) + "}" * len(previous)


def _locate(row, left, right, blocks, limit):
    if not left or not right:
        return "insufficient_prose", None
    row.update(left=left, right=right)
    before = _hits(left, blocks)
    after = _hits(right, blocks)
    if not before or not after:
        return "anchors_not_found", None
    if len(before) != 1 or len(after) != 1:
        return "ambiguous_anchors", None
    (index, _, start), (end_index, end, _) = before[0], after[0]
    if index != end_index or end < start or end - start > limit:
        return "anchors_out_of_range", None
    chapter, tokens, _ = blocks[index]
    gap = tokens[start:end]
    row["chapter"] = chapter
    return "located", gap


def _compare(row, left, right, expected, blocks):
    if left and right:
        row["expected"] = _notation(expected)
    status, gap = _locate(row, left, right, blocks, max(40, len(expected) * 4 + 16))
    if gap is None:
        return status
    if any(char == BARRIER for char, _ in gap):
        return "opaque_epub_gap"
    # Case and punctuation in the prose anchors are exact. Only formula
    # glyphs get the narrowly defined typographic substitutions in _glyphs.
    observed = [glyph for char, roles in gap for glyph in _glyphs(char, roles)]
    row["observed"] = _notation(observed)
    return "match" if observed == expected else "difference"


def _prose_contexts(body):
    contexts = {}

    def visit(node):
        if _tag(node) in SOURCE_SKIP or _tag(node) == "inline-formula":
            return
        # JATS prose paragraphs, including those nested inside ordinary lists.
        if _tag(node) == "p":
            tokens = _compact(_stream(node, source=True))
            for index, (char, _) in enumerate(tokens):
                if isinstance(char, ET.Element):
                    contexts[char] = (_anchor(tokens[:index], left=True),
                                      _anchor(tokens[index + 1:], left=False))
        for child in node:
            visit(child)

    visit(body)
    return contexts


def diagnose(jats, epub):
    body = ET.parse(jats).getroot().find("./{*}body")
    if body is None:
        raise ValueError("No JATS article body")
    blocks = list(_epub_blocks(epub))
    contexts = _prose_contexts(body)
    repetitions = Counter(contexts.values())
    rows = []
    for number, formula in enumerate(body.iterfind(".//{*}inline-formula"), 1):
        row = {"ordinal": number, "id": formula.get("id")}
        math = list(formula.iterfind(f".//{MATHML}math"))
        if formula not in contexts:
            status = "outside_prose"
        else:
            try:
                expected = _math(math[0]) if len(math) == 1 else []
            except UnsupportedMath:
                expected = []
            left, right = contexts[formula]
            if not expected:
                status = "unsupported_source_math"
            elif left and right and repetitions[left, right] > 1:
                status = "ambiguous_source_anchors"
            else:
                status = _compare(row, left, right, expected, blocks)
        rows.append({**row, "status": status})
    return {"counts": dict(Counter(row["status"] for row in rows)), "formulas": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", type=Path)
    parser.add_argument("--jats-dir", type=Path)
    parser.add_argument("--epub-dir", type=Path)
    parser.add_argument("jats", type=Path, nargs="?")
    parser.add_argument("epub", type=Path, nargs="?")
    args = parser.parse_args()
    if all((args.pilot, args.jats_dir, args.epub_dir)) and not (args.jats or args.epub):
        candidates = json.loads(args.pilot.read_text())["drafts"]
        result = {}
        for candidate in candidates:
            name = candidate["candidate_id"]
            result[name] = diagnose(args.jats_dir / f"{name}.xml", args.epub_dir / f"{name}.epub")
    elif args.jats and args.epub and not any((args.pilot, args.jats_dir, args.epub_dir)):
        result = diagnose(args.jats, args.epub)
    else:
        parser.error("provide JATS EPUB or --pilot PILOT --jats-dir DIR --epub-dir DIR")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
