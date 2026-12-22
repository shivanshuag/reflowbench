"""Resolve reviewed text-block moves against exact EPUB-spine evidence."""

from collections import defaultdict

from .epub import _BLOCK, _hidden, _label, _tag


UNSUPPORTED = {"exclude", "figure", "image", "note", "noteref", "table"}


def text_blocks(roots, skip):
    """Collect visible block text, preserving obstacles between text witnesses."""
    blocks, current = [], []

    def flush():
        if value := _label("".join(current).replace("\u00ad", "")):
            blocks.append(value)
        current.clear()

    def visit(node, in_paragraph=False):
        if skip(node) or "hidden" in node.attrib:
            return
        tag = _tag(node)
        if tag in {"img", "svg", "object", "video", "audio"}:
            flush()
            blocks.append(None)
            return
        if _hidden(node):
            return
        is_block = tag in _BLOCK
        if is_block:
            flush()
            if in_paragraph:
                # A nested block cannot turn fragments of a paragraph into
                # standalone boundaries for a reviewed placement.
                blocks.append(None)
        current.append(node.text or "")
        for child in node:
            visit(child, in_paragraph or tag == "p")
            current.append(child.tail or "")
        if is_block:
            flush()
            if in_paragraph:
                blocks.append(None)

    for root in roots:
        visit(root)
        flush()
    return blocks


def _witnesses(nodes, blocks):
    starts = defaultdict(list)
    for index, block in enumerate(blocks):
        if block is not None:
            starts[block.split()[0]].append(index)
    spans = {}
    for key, node in nodes.items():
        phrase = _label(node["text"].replace("\u00ad", ""))
        if not phrase or node["kind"] in UNSUPPORTED:
            continue
        hits = []
        for first in starts[phrase.split()[0]]:
            value = ""
            for last in range(first, len(blocks)):
                block = blocks[last]
                if block is None:
                    break
                value = f"{value} {block}" if value else block
                if value == phrase:
                    hits.append((first, last + 1))
                    break
                if not phrase.startswith(value + " "):
                    break
        if len(hits) == 1:
            spans[key] = hits[0]
    # Distinct reference identities resolving to the same exact span are
    # ambiguous even when the target text appears only once.
    by_span = defaultdict(list)
    for key, span in spans.items():
        by_span[span].append(key)
    return {keys[0]: span for span, keys in by_span.items() if len(keys) == 1}


def _check_slot(slot, nodes, members):
    if not isinstance(slot, dict) or slot.keys() != {"after", "before"}:
        raise ValueError("Placement slot must have after and before anchors")
    after, before = slot["after"], slot["before"]
    if after == before or any(
        anchor is not None and (
            not isinstance(anchor, str) or anchor not in nodes or anchor in members
        ) for anchor in (after, before)
    ):
        raise ValueError("Placement requires distinct stationary anchors")
    return after, before


def _check_rules(rules, nodes):
    if not isinstance(rules, (list, tuple)):
        raise ValueError("Placement rules must be a sequence")
    groups, used = [], set()
    for rule in rules:
        if (not isinstance(rule, dict) or not {"members", "alternatives"} <= rule.keys()
                or rule.keys() - {"members", "alternatives", "canonical", "reason"}):
            raise ValueError("Invalid placement rule fields")
        members = rule["members"]
        if (not isinstance(members, (list, tuple)) or not members
                or any(not isinstance(key, str) or key not in nodes for key in members)
                or used.intersection(members) or len(set(members)) != len(members)):
            raise ValueError("Placement members must be distinct known nodes")
        used.update(members)
        groups.append(tuple(members))
    checked = []
    for rule, members in zip(rules, groups):
        choices = rule["alternatives"]
        if not isinstance(choices, (tuple, list)) or not choices:
            raise ValueError("Placement requires explicit alternatives")
        choices = tuple(_check_slot(slot, nodes, used) for slot in choices)
        canonical = _check_slot(rule["canonical"], nodes, used) if "canonical" in rule else None
        if len(choices) != len(set(choices)) or canonical in choices:
            raise ValueError("Placement slots must be distinct")
        checked.append((members, canonical, choices))
    return checked


def _bounds(slot, spans, count):
    after, before = slot
    if any(anchor is not None and anchor not in spans for anchor in slot):
        return None
    return (spans[after][1] if after is not None else 0,
            spans[before][0] if before is not None else count)


def _reach(edges, keys):
    outgoing = defaultdict(set)
    for a, b in edges:
        outgoing[a].add(b)
    result = {}
    for key in keys:
        seen, pending = set(), list(outgoing[key])
        while pending:
            next_key = pending.pop()
            if next_key not in seen:
                seen.add(next_key)
                pending.extend(outgoing[next_key] - seen)
        result[key] = seen
    return result


def _move(edges, keys, group, slot):
    """Splice the group into its licensed slot without changing stationary order."""
    members = set(group)
    stationary = keys - members
    after, before = slot
    reach = _reach(edges, keys)
    left = {a for a in stationary if a == after or after in reach[a]}
    right = {b for b in stationary if b == before or b in reach.get(before, ())}
    incoming = {(a, b) for a, b in edges if a in stationary and b in members}
    outgoing = {(a, b) for a, b in edges if a in members and b in stationary}
    rewired = edges - incoming - outgoing
    rewired.update((a, d) for a, b in incoming for c, d in outgoing if b == c or c in reach[b])
    rewired.update((a, b) for a, b in incoming if after is not None and a not in right)
    rewired.update((a, b) for a, b in outgoing if before is not None and b not in left)
    rewired.update(zip(group, group[1:]))
    if after is not None:
        rewired.add((after, group[0]))
    if before is not None:
        rewired.add((group[-1], before))
    updated = _reach(rewired, keys)
    if (any(key in updated[key] for key in keys)
            or any((reach[key] ^ updated[key]) & stationary for key in stationary)):
        raise ValueError("Placement would change required stationary reachability")
    return rewired


def _external_neighbors(group, edges, ignored):
    adjacent = defaultdict(set)
    for a, b in edges:
        adjacent[a].add(b)
    seen, neighbors = set(group), set()
    pending = list(group)
    while pending:
        for key in adjacent[pending.pop()] - seen:
            seen.add(key)
            if key in ignored:
                pending.append(key)
            else:
                neighbors.add(key)
    return neighbors


def _canonical(group, edges, spans, reach, ignored):
    members = set(group)
    predecessors = _external_neighbors(group, ((b, a) for a, b in edges), ignored)
    successors = _external_neighbors(group, edges, ignored)
    for member in group:
        for key, span in spans.items():
            if key in members:
                continue
            if ((member in reach[key] and span[1] > spans[member][0])
                    or (key in reach[member] and spans[member][1] > span[0])):
                return False
    return True if (predecessors | successors) <= spans.keys() else None


def _could_fit(slot, position, spans, count):
    """Return whether a missing anchor leaves a move's destination uncertain."""
    if _bounds(slot, spans, count) is not None:
        return False
    after, before = slot
    first, last = position
    return ((first == 0 if after is None else after not in spans or spans[after][1] <= first)
            and (last == count if before is None else before not in spans or last <= spans[before][0]))


def _in_canonical_slot(slot, position, spans, count, members):
    bounds = _bounds(slot, spans, count)
    if bounds is None:
        return None if _could_fit(slot, position, spans, count) else False
    left, right = bounds
    first, last = position
    return (left <= first < last <= right
            and not any(a < right and left < b and key not in members
                        for key, (a, b) in spans.items()))


def _fitting_choices(checked, positions, spans, count, reach):
    slots = defaultdict(list)
    for index, (group, canonical, choices) in enumerate(checked):
        if index not in positions:
            continue
        for choice, slot in enumerate(choices):
            bounds = _bounds(slot, spans, count)
            if bounds is not None and bounds[0] <= positions[index][0] < positions[index][1] <= bounds[1]:
                slots[slot].append((positions[index], index, choice, group))
    for slot, possible in slots.items():
        possible.sort()
        bounds = _bounds(slot, spans, count)
        if (possible[0][0][0], possible[-1][0][1]) != bounds:
            continue
        if any(left[0][1] != right[0][0] or right[3][0] not in reach[left[3][-1]]
               for left, right in zip(possible, possible[1:])):
            continue
        members = {key for _, _, _, group in possible for key in group}
        if any(first < bounds[1] and bounds[0] < last and key not in members
               for key, (first, last) in spans.items()):
            continue
        yield slot, possible


def resolve(graph, rules, blocks):
    """Return the effective edges and aggregate diagnostics for a reviewed EPUB."""
    nodes = {node["id"]: node for node in graph["nodes"]}
    checked = _check_rules(rules, nodes)
    counts = dict.fromkeys(("canonical", "alternative", "invalid", "unresolved"), 0)
    if not checked:
        return graph["order"], {**counts, "unmatched_members": 0, "rules": []}
    base = {tuple(edge) for edge in graph["order"]}
    edges = base
    base_reach = _reach(base, nodes)
    spans = _witnesses(nodes, blocks)
    rows, positions = [], {}
    for index, (group, canonical, choices) in enumerate(checked):
        unmatched = sum(key not in spans for key in group)
        row = {"index": index, "unmatched_members": unmatched}
        rows.append(row)
        if unmatched:
            row["status"] = "unresolved"
            continue
        if any(spans[a][1] != spans[b][0] for a, b in zip(group, group[1:])):
            row["status"] = "invalid"
            continue
        positions[index] = spans[group[0]][0], spans[group[-1]][1]
    for slot, participating in _fitting_choices(checked, positions, spans, len(blocks), base_reach):
        if any("status" in rows[index] for _, index, _, _ in participating):
            continue
        group = tuple(key for _, _, _, members in participating for key in members)
        edges = _move(edges, nodes.keys(), group, slot)
        for _, index, choice, _ in participating:
            rows[index].update(status="alternative", alternative=choice)
    review_members = {key for members, _, _ in checked for key in members}
    stationary_spans = {key: span for key, span in spans.items() if key not in review_members}
    for index, position in positions.items():
        row = rows[index]
        if "status" in row:
            continue
        group, canonical, choices = checked[index]
        known = stationary_spans | {key: spans[key] for key in group}
        fit = _canonical(group, base, known, base_reach, review_members)
        if canonical and fit is not False:
            fit = _in_canonical_slot(canonical, position, known, len(blocks), set(group))
        if fit:
            row["status"] = "canonical"
        else:
            uncertain = fit is None or any(_could_fit(slot, position, spans, len(blocks)) for slot in choices)
            row["status"] = "unresolved" if uncertain else "invalid"
    # If both groups independently fit their canonical stationary boundaries,
    # their relative required order still applies.
    canonical_members = [(key, row) for row, (members, _, _) in zip(rows, checked)
                         if row["status"] == "canonical" for key in members]
    for key, row in canonical_members:
        if any(other in base_reach[key] and spans[key][1] > spans[other][0]
               for other, _ in canonical_members):
            row["status"] = "invalid"
    for row in rows:
        counts[row["status"]] += 1
    return (graph["order"] if edges == base else sorted(edges)), {
        **counts, "unmatched_members": sum(row["unmatched_members"] for row in rows), "rules": rows,
    }
