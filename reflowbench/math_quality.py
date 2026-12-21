"""Compare two EPUBs against the same JATS mathematical obligations."""

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from .epub import _BLOCK, _hidden
from .inline_math import (
    BARRIER, MATHML, UnsupportedMath, _Opaque, _anchor, _compact, _epub_bodies, _epub_blocks, _glyphs, _hits, _locate,
    _math, _notation, _prose_contexts, _stream, _tag,
)


AXES = ("coverage", "visual", "meaning", "structure", "selectable_text")
REVIEW_AXES = set(AXES)
REPRESENTATIONS = {"image", "native_math", "text", "mixed", "other", "absent"}
CONTAINERS = {"disp-formula-group", "fig", "fig-group", "table-wrap", "table-wrap-group"}
FORMULA_TAGS = {"inline-formula", "disp-formula"}


def _sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _reviews(path, source_hash, epub_hashes, count):
    if path is None:
        return {}
    data = json.loads(path.read_text(), object_pairs_hook=_unique_object)
    if (not isinstance(data, dict) or set(data) != {"version", "reviews"}
        or type(data["version"]) is not int or data["version"] != 1
        or not isinstance(data["reviews"], list)):
        raise ValueError("Expected version 1 math reviews")
    result = {}
    required = {"jats_sha256", "epub_sha256", "ordinal", "axes", "evidence"}
    for record in data["reviews"]:
        if not isinstance(record, dict) or not required <= record.keys() <= required | {"representation"}:
            raise ValueError("Invalid math review fields")
        source, epub, ordinal = (record[key] for key in ("jats_sha256", "epub_sha256", "ordinal"))
        if (not isinstance(source, str) or not isinstance(epub, str)
            or not re.fullmatch("[0-9a-f]{64}", source) or not re.fullmatch("[0-9a-f]{64}", epub)
            or type(ordinal) is not int or not 1 <= ordinal <= count):
            raise ValueError("Invalid math review pins")
        if source != source_hash or epub not in epub_hashes:
            raise ValueError(f"Stale math review for formula {ordinal}")
        key = (epub, ordinal)
        if key in result:
            raise ValueError(f"Duplicate math review for formula {ordinal}")
        axes = record["axes"]
        evidence = record["evidence"]
        representation = record.get("representation")
        if (not isinstance(axes, dict) or not axes or not axes.keys() <= REVIEW_AXES
            or any(type(value) is not bool for value in axes.values())
            or not isinstance(evidence, str) or not evidence.strip()
            or ("representation" in record and
                (not isinstance(representation, str) or representation not in REPRESENTATIONS))):
            raise ValueError(f"Invalid math review evidence for formula {ordinal}")
        result[key] = record
    return result


def _kind(node):
    if node.tag == f"{MATHML}math":
        return "native_math"
    if _tag(node) in {"img", "image", "svg"}:
        return "image"
    return "other"


def _tree(node):
    return (node.tag, node.attrib, node.text,
            tuple((_tree(child), child.tail) for child in node))


def _measure(row, gap, expected, source_math, *, objective=False):
    axes = row["axes"]
    opaque = [char.node for char, _ in gap if isinstance(char, _Opaque)]
    barriers = sum(char == BARRIER for char, _ in gap)
    observed = [glyph for char, roles in gap if char != BARRIER
                for glyph in _glyphs(char, roles, strict=True)]
    row["observed"] = _notation(observed)
    row["dom_text_present"] = bool(observed) if not barriers or observed else None
    if barriers:
        kinds = {_kind(node) for node in opaque}
        if barriers > len(opaque):
            kinds.add("other")
        if observed:
            kinds.add("text")
        row["representation"] = next(iter(kinds)) if len(kinds) == 1 else "mixed"
        row["opaque_elements"] = [{"tag": _tag(node), "attributes": node.attrib} for node in opaque]
        if row["representation"] == "image":
            axes["selectable_text"] = False
            row["dom_text_present"] = False
            if objective and any(_tag(child) == "text" for node in opaque for child in node.iter()):
                axes["selectable_text"] = None
                row["dom_text_present"] = None
        if (row["representation"] == "native_math" and len(opaque) == 1 and source_math is not None
            and _tree(opaque[0]) == _tree(source_math)):
            axes.update(coverage=True, structure=True)
        return
    if not observed:
        row["representation"] = "empty_gap"
        axes["selectable_text"] = False
        return
    row["representation"] = "text"
    if expected:
        same_glyphs = [char for char, _ in observed] == [char for char, _ in expected]
        axes["selectable_text"] = same_glyphs
        if same_glyphs:
            axes.update(coverage=True, structure=observed == expected)


def _assess(formula, source_math, expected, context, repetitions, blocks, *, objective=False):
    row = {"axes": dict.fromkeys(AXES), "representation": "unresolved"}
    if not context:
        row["location"] = "display_unresolved" if _tag(formula) == "disp-formula" else "outside_prose"
        return row
    left, right = context
    if left and right and repetitions[context] > 1:
        row["location"] = "ambiguous_source_anchors"
        return row
    row["location"], gap = _locate(row, left, right, blocks, max(40, len(expected) * 4 + 16))
    if gap is not None:
        _measure(row, gap, expected, source_math, objective=objective)
    return row


def _displays(body):
    contexts = {}
    for parent in body.iter():
        children = list(parent)
        for left, formula, right in zip(children, children[1:], children[2:]):
            if _tag(formula) == "disp-formula" and _tag(left) == _tag(right) == "p":
                before = _anchor(_compact(_stream(left, source=True)), left=True)
                after = _anchor(_compact(_stream(right, source=True)), left=False)
                if before and after:
                    contexts[formula] = before, after
    return contexts


def _display_blocks(epub):
    blocks, sibling_blocks, identifiers = [], {}, Counter()
    for chapter, body in _epub_bodies(epub):
        identifiers.update(node.get("id") for node in body.iter() if node.get("id"))

        def visit(parent):
            if _hidden(parent):
                return
            for position, child in enumerate(parent):
                if _hidden(child) and _tag(child) != "svg":
                    continue
                visit(child)
                if _tag(child) not in _BLOCK | {"math", "img", "svg", "image"}:
                    continue
                tokens = _compact(_stream(child, identify=True))
                if not tokens or any(char == BARRIER and not isinstance(char, _Opaque)
                                     for char, _ in tokens):
                    continue
                block = chapter, tokens, "".join(char for char, _ in tokens)
                sibling_blocks[parent, position] = len(blocks)
                blocks.append((block, child, parent, position))

        visit(body)
    return blocks, sibling_blocks, identifiers


def _display_location(identifier, context, counts, edition):
    blocks, siblings, identifiers = edition
    if identifier and identifiers[identifier] > 1:
        return "ambiguous_display_id", None
    for block, child, _, _ in blocks:
        if identifier and child.get("id") == identifier:
            return "display_id", (block, child)
    if context is None or counts[context] != 1:
        return "display_unresolved", None
    plain = [block for block, _, _, _ in blocks]
    before, after = (_hits(anchor, plain) for anchor in context)
    if len(before) == len(after) == 1:
        (first, _, end), (last, start, _) = before[0], after[0]
        (_, _, left), left_node, parent, position = blocks[first]
        (_, _, right), right_node, right_parent, right_position = blocks[last]
        between = siblings.get((parent, position + 1))
        if (parent is right_parent and right_position == position + 2
            and _tag(left_node) == _tag(right_node) == "p" and between is not None
            and not left[end:].strip() and not right[:start].strip()):
            return "display_bracket", blocks[between][:2]
    return "display_unresolved", None


def _objective_display(result, formula, expected, source_math, context, counts, edition, source_ids):
    identifier = formula.get("id")
    result["location"], match = _display_location(
        identifier if source_ids[identifier] == 1 else None, context, counts, edition)
    if match is None:
        return
    (chapter, tokens, text), node = match
    label = formula.find("{*}label")
    literal = " ".join("".join(label.itertext()).split()) if label is not None else ""
    if literal and text.rstrip().endswith(" " + literal):
        tokens = tokens[:len(text.rstrip()) - len(literal)]
    result["chapter"] = chapter
    _measure(result, tokens, expected, source_math, objective=True)
    return {node, *(char.node for char, _ in tokens if isinstance(char, _Opaque))}


def _unresolved_shared():
    return {"axes": dict.fromkeys(AXES), "representation": "unresolved",
            "location": "shared_epub_span"}


def _reject_shared_inline(rows, claims):
    for side, spans in claims.items():
        ordered = sorted(spans)
        for index, (block, start, end, row_index) in enumerate(ordered):
            for other_block, other_start, other_end, other_row in ordered[index + 1:]:
                if other_block != block or other_start > end:
                    break
                if other_start < end or (start, end) == (other_start, other_end):
                    for rejected in (row_index, other_row):
                        rows[rejected][side] = _unresolved_shared()


def _apply_review(row, record):
    if record is None:
        return
    representation = record.get("representation", row["representation"])
    if row["representation"] not in {"unresolved", "empty_gap", representation}:
        raise ValueError(f"Review conflicts with detected representation for formula {record['ordinal']}")
    axes = {**row["axes"], **record["axes"]}
    if (representation == "unresolved" and any(value is True for value in axes.values())
        or representation == "absent" and any(value is True for value in axes.values())
        or representation == "image" and axes["selectable_text"] is True
        or axes["coverage"] is False and any(axes[axis] is True for axis in ("visual", "meaning", "structure"))):
        raise ValueError(f"Review credit conflicts with representation for formula {record['ordinal']}")
    if representation == "absent":
        axes = dict.fromkeys(AXES, False)
    elif representation == "image":
        axes["selectable_text"] = False
    row.update(representation=representation, axes=axes, review=record)


def _totals(rows):
    names = ("fail", "pass")
    return {
        "representation": dict(Counter(row["representation"] for row in rows)),
        "location": dict(Counter(row["location"] for row in rows)),
        "axes": {
            axis: {status: count for status, count in Counter(
                "unresolved" if row["axes"][axis] is None else names[row["axes"][axis]]
                for row in rows
            ).items()}
            for axis in AXES
        },
    }


def _inventory(node, path="/article/body[1]", ancestors=()):
    tag = _tag(node)
    if tag in FORMULA_TAGS:
        yield node, path, ancestors
    if tag in CONTAINERS | FORMULA_TAGS:
        ancestors = (*ancestors, path)
    positions = Counter()
    for child in node:
        name = _tag(child)
        positions[name] += 1
        yield from _inventory(child, f"{path}/{name}[{positions[name]}]", ancestors)


def compare(jats, baseline, candidate, *, reviews=None, objective=False):
    candidates = {"baseline": baseline, "candidate": candidate}
    epub_hashes = {side: _sha256(path) for side, path in candidates.items()}
    source_bytes = jats.read_bytes()
    source_hash = hashlib.sha256(source_bytes).hexdigest()
    body = ET.fromstring(source_bytes).find("./{*}body")
    if body is None:
        raise ValueError("No JATS article body")
    formulas = list(_inventory(body))
    pinned = _reviews(reviews, source_hash, set(epub_hashes.values()), len(formulas))
    contexts = _prose_contexts(body)
    repetitions = Counter(contexts.values())
    blocks = {side: list(_epub_blocks(path, identify=True)) for side, path in candidates.items()}
    displays = _displays(body) if objective else {}
    display_counts = Counter(displays.values())
    editions = {side: _display_blocks(path) for side, path in candidates.items()} if objective else {}
    claims = {side: [] for side in candidates}
    display_claims = {side: {} for side in candidates}
    source_ids = Counter(formula.get("id") for formula, _, _ in formulas)
    reviewed = {}
    rows = []
    for ordinal, (formula, path, ancestors) in enumerate(formulas, 1):
        math = list(formula.iterfind(f".//{MATHML}math"))
        source_math = math[0] if len(math) == 1 else None
        try:
            expected = _math(source_math, strict=True) if source_math is not None else []
        except UnsupportedMath:
            expected = []
        row = {"ordinal": ordinal, "id": formula.get("id"), "role": _tag(formula),
               "source_path": path, "enclosing_obligations": ancestors,
               "source_support": "bounded" if expected else "unsupported",
               "expected": _notation(expected) if expected else None}
        for side, chapter_blocks in blocks.items():
            record = pinned.get((epub_hashes[side], ordinal))
            result = _assess(formula, source_math, expected, contexts.get(formula),
                             repetitions, chapter_blocks, objective=objective and record is None)
            if record is not None:
                _apply_review(result, record)
                reviewed[ordinal - 1, side] = result
            if objective:
                if _tag(formula) == "disp-formula" and record is None:
                    nodes = _objective_display(result, formula, expected, source_math,
                                               displays.get(formula), display_counts, editions[side],
                                               source_ids)
                    for node in nodes or ():
                        display_claims[side].setdefault(node, []).append(ordinal - 1)
                if result["location"] == "located":
                    [(idx, _, start)] = _hits(result["left"], chapter_blocks)
                    [(_, end, _)] = _hits(result["right"], chapter_blocks)
                    claims[side].append((idx, start, end, ordinal - 1))
            row[side] = result
        rows.append(row)
    if objective:
        _reject_shared_inline(rows, claims)
        for side, by_node in display_claims.items():
            for ordinals in by_node.values():
                if len(ordinals) > 1:
                    for index in ordinals:
                        rows[index][side] = _unresolved_shared()
        for (index, side), result in reviewed.items():
            rows[index][side] = result
    return {
        "jats_sha256": source_hash, "epub_sha256": epub_hashes,
        "source_formulas": len(rows),
        "source_support": dict(Counter(row["source_support"] for row in rows)),
        "totals": {side: _totals([row[side] for row in rows]) for side in blocks},
        "by_role": {
            role: {side: _totals([row[side] for row in rows if row["role"] == role]) for side in blocks}
            for role in sorted(FORMULA_TAGS)
        },
        "paired_axes": {
            axis: [
                {"baseline": left, "candidate": right, "count": count}
                for (left, right), count in Counter(
                    (row["baseline"]["axes"][axis], row["candidate"]["axes"][axis]) for row in rows
                ).items()
            ]
            for axis in AXES
        },
        "formulas": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jats", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--reviews", type=Path)
    parser.add_argument("--objective", action="store_true")
    args = parser.parse_args()
    try:
        result = compare(args.jats, args.baseline, args.candidate, reviews=args.reviews, objective=args.objective)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
