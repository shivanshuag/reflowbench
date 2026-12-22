"""Check source prose boundaries and required order in the EPUB spine."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
import re

from .content_alignment import _occurrences, align
from .epub import _BLOCK, _hidden, _label, _tag
from .semantic_score import _note, _noteref, _read, placement_order


PROSE = {"paragraph", "lead"}
CONTEXT = 22
SKIP = {"figure", "table"}


def _fragments(node, chunks, current):
    """Record structural breaks without interpreting source whitespace as markup."""
    tag = _tag(node)
    if _hidden(node) or _note(node) or _noteref(node):
        return
    is_block = tag in _BLOCK
    if is_block:
        chunks.append("".join(current))
        current.clear()
    if tag not in SKIP:
        if node.text:
            current.append(node.text)
        for child in node:
            _fragments(child, chunks, current)
            if child.tail:
                current.append(child.tail)
    if is_block:
        chunks.append("".join(current))
        current.clear()


def _spine(roots):
    blocks = []
    for body in roots.values():
        chunks, current = [], []
        _fragments(body, chunks, current)
        chunks.append("".join(current))
        blocks.extend(value for chunk in chunks if (value := _label(chunk.replace("\u00ad", ""))))
    boundaries = []
    offset = 0
    for block in blocks:
        offset += len(block)
        boundaries.append(offset)
        offset += 1
    return blocks, boundaries[:-1]


def _compact(text):
    return re.sub(r"\s+", "", text)


def _boundary_witnesses(blocks, boundaries, parts):
    """Find unique exact local context on both sides of a structural break."""
    sources = [(identifier, [_compact(line) for line in lines])
               for identifier, lines in parts.items()]
    witnesses = defaultdict(set)
    compact_blocks = [_compact(block) for block in blocks]
    output = "".join(compact_blocks)
    for boundary, a, b in zip(boundaries, compact_blocks, compact_blocks[1:]):
        # Some PDF converters retain a visible line-end hyphen inside a word.
        leads = {a[-CONTEXT:]}
        if a.endswith("-") and len(a) > CONTEXT:
            leads.add(a[-CONTEXT-1:-1])
        if len(a) < CONTEXT or len(b) < CONTEXT:
            continue
        tails = b[:CONTEXT]
        phrases = {lead + tails for lead in leads}
        hits = [identifier for identifier, lines in sources
                for line in lines for phrase in phrases
                for _ in range(line.count(phrase))]
        observed = {lead + tails for lead in leads if lead + tails in output}
        if len(hits) == 1 and sum(output.count(phrase) for phrase in observed) == 1:
            witnesses[hits[0]].add(boundary)
    return witnesses


def _required_inversions(edges, spans):
    outgoing = defaultdict(set)
    for first, second in edges:
        outgoing[first].add(second)
    inversions = set()
    for first, span in spans.items():
        seen, pending = set(), list(outgoing[first])
        while pending:
            second = pending.pop()
            if second in seen:
                continue
            seen.add(second)
            if second in spans and spans[second]["end"] <= span["start"]:
                inversions.add((first, second))
            pending.extend(outgoing[second])
    return inversions


def _source_parts(units, permitted_breaks):
    identifiers = {unit["id"] for unit in units}
    if permitted_breaks.keys() - identifiers:
        raise ValueError("Permitted break must identify a prose unit")
    parts = {}
    for unit in units:
        identifier, text = unit["id"], unit["text"]
        breaks = permitted_breaks.get(identifier, ())
        if any(type(offset) is not int or not 0 < offset < len(text) for offset in breaks):
            raise ValueError("Permitted break must be inside source text")
        boundaries = sorted({0, len(text), *breaks})
        parts[identifier] = [
            _label(line.replace("\u00ad", ""))
            for first, last in zip(boundaries, boundaries[1:])
            for line in text[first:last].splitlines() if line.strip()
        ]
    return parts


def score_flow(epub_path, graph, permitted_breaks=None, *, placement_rules=None, placement_evidence=False,
               strict_evidence=False, include_passages=False, observed_passages=None):
    """Count prose units with verified flow, confirmed defects or unknown status."""
    units = [node for node in graph["nodes"] if node["kind"] in PROSE]
    parts = _source_parts(units, permitted_breaks or {})
    roots, _ = _read(epub_path)
    blocks, boundaries = _spine(roots)
    text = " ".join(blocks)
    normalized = [{"id": unit["id"], "text": _label(unit["text"].replace("\u00ad", ""))}
                  for unit in units]
    matches = align(normalized, text)["matches"]
    # Fuzzy matches support content investigation. A flow pass requires an
    # unambiguous, complete match; split failures can also use local witnesses.
    spans = {match["id"]: match for match in matches
             if match["method"] in {"exact", "whitespace"}}
    witnessed = _boundary_witnesses(blocks, boundaries, parts)
    splits = set(witnessed)
    locations = defaultdict(list)
    by_id = {unit["id"]: unit for unit in units}
    for identifier, match in spans.items():
        first = bisect_right(boundaries, match["start"])
        last = bisect_left(boundaries, match["end"])
        if first != last:
            portions = [_compact(text[a:b]) for a, b in zip(
                [match["start"], *boundaries[first:last]],
                [*boundaries[first:last], match["end"]],
            )]
            expected_breaks = set()
            offset = 0
            for line in parts[identifier][:-1]:
                offset += len(_compact(line))
                expected_breaks.add(offset)
            observed_breaks = set()
            offset = 0
            for portion in portions[:-1]:
                offset += len(portion)
                observed_breaks.add(offset)
            unexpected = observed_breaks - expected_breaks
            if unexpected:
                splits.add(identifier)
                for boundary, offset in zip(boundaries[first:last], sorted(observed_breaks), strict=True):
                    if offset in unexpected:
                        witnessed[identifier].add(boundary)
        for block in range(first, last + 1):
            locations[block].append(identifier)
    merges = set()
    merged = set()
    for identifiers in locations.values():
        identifiers.sort(key=lambda identifier: spans[identifier]["start"])
        for first, second in zip(identifiers, identifiers[1:]):
            if by_id[second].get("continuation_of") != first:
                merges.add((first, second))
                merged.update((first, second))
    edges = graph["order"]
    placement = {}
    if placement_rules is not None:
        edges, placement["placement_order"] = placement_order(
            roots, graph, placement_rules, enhanced=placement_evidence,
            confirm_interruptions=strict_evidence)
    inversions = _required_inversions(edges, spans)
    failed = splits | merged | {identifier for pair in inversions for identifier in pair}
    passed = spans.keys() - failed
    result = {
        "expected": len(units),
        "passed": len(passed),
        "failed": len(failed),
        "unknown": len(units) - len(failed | passed),
        "splits": len(splits),
        "merges": len(merges),
        "inversions": len(inversions),
        **placement,
    }

    if include_passages:
        result["passages"] = {
            identifier: {
                "status": "passed" if identifier in passed else "failed" if identifier in failed else "unknown",
                "split": identifier in splits,
            }
            for identifier in by_id
        }
        if observed_passages is not None:
            for identifier, row in result["passages"].items():
                observed = _label(observed_passages.get(identifier, "").replace("\u00ad", ""))
                occurrences = list(_occurrences(observed, text)) if observed else []
                if len(occurrences) != 1:
                    row.update(status="unknown", split=False)
                    continue
                start, end = occurrences[0]
                match = spans.get(identifier)
                row["split"] = any(start < boundary < end
                                   for boundary in witnessed.get(identifier, ()))
                same_match = match and (start, end) == (match["start"], match["end"])
                if not row["split"] and not same_match:
                    row["status"] = "unknown"
    return result
