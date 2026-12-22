"""Score supported semantic relations in an EPUB against a reviewed graph."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

from . import placement
from .epub import _BLOCK, _EPUB_TYPE, _hidden, _label, _tag, _target, _value
from .semantic_reference import read, verify_frozen


def _meaning(node, types, roles):
    return bool(types.intersection(node.get(_EPUB_TYPE, "").split())
                or roles.intersection(node.get("role", "").split()))


def _noteref(node):
    return _tag(node) == "a" and _meaning(node, {"noteref"}, {"doc-noteref"})


def _note(node):
    return _meaning(node, {"footnote", "endnote", "rearnote"},
                    {"doc-footnote", "doc-endnote"})


def _href(path, node):
    href = node.get("href")
    if not href:
        return None
    try:
        return _target(path, href)
    except ValueError:
        return None


def _read(path, *, navigation_evidence=False):
    roots, navigation = {}, []
    with ZipFile(path) as archive:
        container = ET.fromstring(archive.read("META-INF/container.xml"))
        package = container.find(".//{*}rootfile")
        if package is None:
            raise ValueError("EPUB package missing")
        opf = package.attrib["full-path"]
        root = ET.fromstring(archive.read(opf))
        items = {item.attrib["id"]: item for item in root.findall("./{*}manifest/{*}item")}

        def load(item):
            location, _ = _target(opf, item.attrib["href"])
            return location, ET.fromstring(archive.read(location))

        spine = root.find("{*}spine")
        if spine is None:
            raise ValueError("EPUB spine missing")
        for item in spine.findall("{*}itemref"):
            manifest = items[item.attrib["idref"]]
            if manifest.get("media-type") != "application/xhtml+xml":
                continue
            location, html = load(manifest)
            body = html.find("{*}body")
            if body is None or location in roots:
                raise ValueError("Missing XHTML body or repeated spine item")
            roots[location] = body
        if not roots:
            raise ValueError("No XHTML spine")
        has_toc = False
        for item in items.values():
            if "nav" in item.get("properties", "").split():
                if navigation_evidence:
                    try:
                        location, html = load(item)
                    except (ET.ParseError, KeyError, TypeError, ValueError):
                        continue
                    toc = next((node for node in html.iterfind(".//{*}nav")
                                if _meaning(node, {"toc"}, {"doc-toc"})), None)
                    if toc is not None:
                        navigation = _nav_entries(location, toc, strict=True)
                        has_toc = True
                        break
                else:
                    location, html = load(item)
                    navigation.extend(_navigation(location, html))
        if navigation_evidence and not has_toc:
            ncx = items.get(spine.get("toc"))
            if ncx is not None and ncx.get("media-type") == "application/x-dtbncx+xml":
                try:
                    location, toc = load(ncx)
                except (ET.ParseError, KeyError, TypeError, ValueError):
                    pass
                else:
                    navigation = _ncx_navigation(location, toc)
    return roots, navigation


def _local_navigation_target(path, href):
    if not href:
        return None
    try:
        url = urlsplit(href)
        if url.query or url.path.startswith("/") or "\\" in url.path:
            return None
        address = _target(path, href)
        if address is not None and not address[0].startswith(("/", "../")) and address[0] != "..":
            return address
    except ValueError:
        pass
    return None


def _nav_entries(path, toc, *, strict=False, offset=0):
    entries = []

    def visit(node, parent, depth):
        if _hidden(node):
            return
        if _tag(node) == "li":
            label = next((child for child in node if _tag(child) in {"a", "span"}
                          and not _hidden(child)), None)
            if label is not None:
                previous, parent = parent, offset + len(entries)
                address = _local_navigation_target(path, label.get("href")) if strict else _href(path, label)
                entries.append((_value(label), address, previous, depth))
                depth += 1
        for child in node:
            visit(child, parent, depth)

    for child in toc:
        visit(child, None, 1)
    return entries


def _navigation(path, html):
    entries = []
    for toc in html.iterfind(".//{*}nav"):
        if _meaning(toc, {"toc"}, {"doc-toc"}) and "hidden" not in toc.attrib:
            entries.extend(_nav_entries(path, toc, offset=len(entries)))
    return entries


def _ncx_navigation(path, root):
    entries = []

    def visit(container, parent, depth):
        for point in container.findall("{*}navPoint"):
            label = point.find("./{*}navLabel/{*}text")
            target = point.find("./{*}content")
            address = _local_navigation_target(path, target.get("src")) if target is not None else None
            index = len(entries)
            entries.append((_value(label) if label is not None else "", address, parent, depth))
            visit(point, index, depth + 1)

    nav_map = root.find("{*}navMap")
    if nav_map is not None:
        visit(nav_map, None, 1)
    return entries


class Spine:
    def __init__(self, roots, *, unique_targets=False):
        self.path, self.start, self.end, self.parent = {}, {}, {}, {}
        self.ids = defaultdict(list)
        self.duplicate_ids = set()
        self.events = []
        for path, body in roots.items():
            if unique_targets:
                counts = Counter(node.get("id") for node in body.iter() if node.get("id"))
                self.duplicate_ids.update((path, key) for key, count in counts.items() if count > 1)
            self.visit(path, body, None)

    def visit(self, path, node, parent):
        if _hidden(node):
            return
        self.path[node], self.start[node], self.parent[node] = path, len(self.events), parent
        self.events.append((node, node.text or ""))
        if node.get("id"):
            self.ids[path, node.get("id")].append(node)
        if parent is None:
            self.ids[path, ""].append(node)
        for child in node:
            self.visit(path, child, node)
            if child.tail:
                self.events.append((node, child.tail))
        if _tag(node) in _BLOCK or parent is None:
            self.events.append((node, " "))
        self.end[node] = len(self.events)

    def resolve(self, path, node):
        return self.target(_href(path, node))

    def target(self, address):
        matches = self.ids.get(address, ())
        return matches[0] if len(matches) == 1 and address not in self.duplicate_ids else None

    def inside(self, node, container):
        return self.start[container] <= self.start[node] < self.end[container]

    def ancestors(self, node):
        while node is not None:
            yield node
            node = self.parent[node]


def _flat(node, skip):
    if node in skip or _hidden(node):
        return ""
    text = (node.text or "") + "".join(_flat(child, skip) + (child.tail or "") for child in node)
    return f" {text} " if _tag(node) in _BLOCK else text


def _marker_label(text):
    value = _label(text)
    return value.strip(" [](){}.*†‡↩↑\u2020\ufe0e\ufe0f") or value


def _body_matches(actual, expected, label):
    # Labels may be supplied by list numbering, as a prefix, or by the backlink.
    if actual == expected:
        return True
    prefix = r"^(?:" + re.escape(label) + r"|\[" + re.escape(label) + r"\])(?:[.):]|\s)+\s*"
    return bool(label) and re.sub(prefix, "", actual, count=1) == expected


def _rate(matched, expected, actual=None):
    result = {"matched": matched, "expected": expected,
              "recall": matched / expected if expected else None}
    if actual is not None:
        result.update(actual=actual, precision=matched / actual if actual else None)
    return result


def _unique(rows):
    labels = defaultdict(list)
    for key, label in rows:
        labels[label].append(key)
    return {label: keys[0] for label, keys in labels.items() if label and len(keys) == 1}


@dataclass
class NoteCandidate:
    container: ET.Element
    matches: set
    returns: tuple


def _note_candidates(spine, notes, markers):
    designated = {node for node in spine.start if _note(node)}
    targets = {spine.resolve(spine.path[marker], marker) for marker in markers}
    targets.discard(None)
    possible = designated | {
        next((parent for parent in spine.ancestors(target) if _note(parent)), target)
        for target in targets if _tag(target) != "body"
    }
    candidates = {}
    for node in sorted(possible, key=spine.start.get):
        links = tuple(link for link in spine.start if _tag(link) == "a"
                      and spine.inside(link, node) and link.get("href"))
        # Strip return controls only. Hyperlinked citations remain in the note text.
        returns = tuple(link for link in links if
                        spine.resolve(spine.path[link], link) in markers
                        or _meaning(link, {"backlink"}, {"doc-backlink"})
                        or _value(link) in {"↩", "↵", "↑", "⤴", "↩︎", "↩️"})
        body = _label(_flat(node, set(returns)))
        matches = {key for key, note in notes.items() if _body_matches(
            body, _label(note["text"]), _marker_label(note["label"]))}
        if node in designated or matches:
            candidates[node] = NoteCandidate(node, matches, returns)
    return candidates


def _spans(spine, expected, skip):
    """Get unique exact main-text spans, including paragraphs split between XHTML blocks."""
    chars, positions = [], []
    suppressed_until = 0
    for i, (node, value) in enumerate(spine.events):
        if i < suppressed_until:
            continue
        if node in skip:
            # Only entry events can start a suppressed range. Tail events belong
            # to their parent and retain the prose after a skipped marker or note.
            if i == spine.start[node]:
                suppressed_until = spine.end[node]
            continue
        if i == spine.start[node] and _tag(node) in _BLOCK:
            chars.append(" ")
            positions.append(i)
        chars.append(value)
        positions.extend([i] * len(value))
    raw = "".join(chars)
    tokens = list(re.finditer(r"\S+", raw))
    stream, source = [], []
    for token in tokens:
        value = _label(token[0])
        stream.append(value)
        original = positions[token.start():token.end()]
        if value == token[0]:
            source.extend(original)
        else:
            mapped = []
            for offset, position in enumerate(original, start=1):
                normalized_length = len(unicodedata.normalize("NFC", token[0][:offset]))
                # Combining characters can leave the normalized length unchanged.
                if normalized_length < len(mapped):
                    del mapped[normalized_length:]
                mapped.extend([position] * (normalized_length - len(mapped)))
            source.extend(mapped)
        source.append(positions[token.end() - 1])
    searchable = " ".join(stream)
    spans = {}
    for key, value in expected.items():
        if not value:
            continue
        hits = re.finditer(_phrase_pattern(value), searchable)
        first = next(hits, None)
        if first is not None and next(hits, None) is None:
            spans[key] = source[first.start():first.end()]
    return spans


def _block(spine, node):
    return next(parent for parent in spine.ancestors(node)
                if _tag(parent) in _BLOCK or _tag(parent) == "body")


def _context(spine, marker, anchor, offset, spans, skip):
    if anchor["id"] not in spans:
        return False
    span = spans[anchor["id"]]
    first, last = span[0], span[-1]
    position = spine.start[marker]
    if offset is not None:
        text = anchor["text"]
        if type(offset) is not int or not 0 <= offset <= len(text):
            return False
        left, right = _label(text[:offset]), _label(text[offset:])
        whole = _label(text)
        if left + right == whole:
            start = end = len(left)
        elif left + " " + right == whole:
            start, end = len(left), len(left) + 1
        else:
            return False
        if position < first or position > last:
            block = _block(spine, marker)
            if not spine.start[block] <= first <= last < spine.end[block]:
                return False
            if _label(_flat(block, skip)) != whole:
                return False
        return start <= bisect_left(span, position) <= end
    if first <= position <= last:
        return True
    block = _block(spine, marker)
    if not (spine.start[block] <= first <= last < spine.end[block]):
        return False
    # A marker may sit at the edge of the source anchor inside its paragraph.
    plain = _label(_flat(block, skip))
    return plain == _label(anchor["text"])


def _placements(spine, marker, note, headings, prose):
    paragraph = _block(spine, marker)
    note_start, note_end = spine.start[note], spine.end[note]
    marker_start = spine.start[marker]
    if note_start <= marker_start:
        return set()
    if spine.inside(note, paragraph):
        return {"inline"}
    allowed = set()
    if (spine.path[marker] == spine.path[note]
            and not any(spine.end[paragraph] <= position < note_start for position in prose)):
        allowed.add("after-paragraph")
    if not any(position >= note_end for position in prose):
        allowed.add("book-end")
    # The next heading closes the current prose segment. XHTML boundaries
    # serve the same purpose even when a section has no heading.
    boundary = min((spine.start[h] for h in headings if spine.start[h] > marker_start),
                   default=len(spine.events))
    if (spine.path[marker] == spine.path[note] and note_start < boundary
            and not any(note_end <= position < boundary and spine.path[node] == spine.path[note]
                        for position, node in ((i, spine.events[i][0]) for i in prose))):
        allowed.add("section-end")
    return allowed


def _phrase_pattern(value, labels=()):
    starts = [r"(?<!\w)"]
    # A flattened numeric note label sometimes touches the first word.
    starts.extend(r"(?<=(?<!\w)" + re.escape(label) + ")" for label in labels)
    prefix = "" if _unsegmented(value[0]) else "(?:" + "|".join(starts) + ")"
    suffix = "" if _unsegmented(value[-1]) else r"(?!\w)"
    return prefix + re.escape(value) + suffix


def _selectable_notes(spine, notes):
    # Match each physical text occurrence once, even when expected note bodies
    # repeat or one body's text is contained inside another.
    text = _label(" ".join(_flat(node, set()) for node, parent in spine.parent.items()
                           if parent is None))
    expected = Counter()
    labels = defaultdict(set)
    for note in notes.values():
        value = _label(note["text"])
        expected[value] += 1
        label = _marker_label(note["label"])
        if label.isdecimal():
            labels[value].add(label)
    occupied = set()
    matched = 0
    for value in sorted(expected, key=lambda value: (-len(value), value)):
        if not value:
            continue
        remaining = expected[value]
        for hit in re.finditer(_phrase_pattern(value, sorted(labels[value])), text):
            positions = range(hit.start(), hit.end())
            if occupied.isdisjoint(positions):
                occupied.update(positions)
                matched += 1
                remaining -= 1
                if not remaining:
                    break
    return _rate(matched, len(notes))


def _score_notes(spine, nodes, headings, *, navigation_evidence=False):
    notes = {key: node for key, node in nodes.items() if node["kind"] == "note"}
    references = {key: nodes[note["marker"]] for key, note in notes.items()}
    labels = {_marker_label(node["text"]) for node in references.values()}
    typed_markers = {node for node in spine.start if _noteref(node)}
    plausible = typed_markers | {node for node in spine.start if _tag(node) == "a"
                           and node.get("href") and _marker_label(_value(node)) in labels}
    candidates = _note_candidates(spine, notes, plausible)
    # A linked marker can also be recognized through a semantic or exact body.
    destinations = {marker: spine.resolve(spine.path[marker], marker) for marker in plausible}
    routed = {marker: [body for note, body in candidates.items() if spine.inside(target, note)]
              for marker, target in destinations.items() if target is not None}
    markers = typed_markers | {marker for marker, bodies in routed.items() if bodies}
    internal = sum(
        any(_note(body.container) and any(spine.resolve(spine.path[link], link) is marker
                                         for link in body.returns)
            for body in routed.get(marker, ()))
        for marker in typed_markers
    )
    skip = markers | candidates.keys()
    anchors = {ref["anchor"]: _label(nodes[ref["anchor"]]["text"]) for ref in references.values()}
    spans = _spans(spine, anchors, skip)
    prose = [i for i, (node, value) in enumerate(spine.events)
             if value.strip() and not any(spine.inside(node, omitted) for omitted in skip)]
    counts = Counter()
    target_evidence = Counter()
    used_markers, used_bodies = set(), set()
    for key, note in notes.items():
        ref = references[key]
        anchor = nodes[ref["anchor"]]
        label = _marker_label(ref["text"])
        bodies = [candidate for candidate in candidates.values()
                  if key in candidate.matches and candidate.container not in used_bodies]
        found = [marker for marker in markers - used_markers
                 if _marker_label(_value(marker)) == label
                 and _context(spine, marker, anchor, ref.get("offset"), spans, skip)]
        if len(found) == 1:
            marker = found[0]
            used_markers.add(marker)
            counts["marker"] += 1
            if navigation_evidence:
                destination = destinations.get(marker)
                identities = {identity for candidate in routed.get(marker, ()) for identity in candidate.matches}
                if destination is None:
                    target_evidence["broken"] += 1
                elif identities == {key}:
                    target_evidence["correct"] += 1
                elif len(identities) == 1:
                    target_evidence["wrong"] += 1
                else:
                    target_evidence["unverified"] += 1
            linked = [body for body in routed.get(marker, ()) if body in bodies]
            if len(linked) == 1:
                body = linked[0]
                counts["forward"] += 1
                returned = any(spine.resolve(spine.path[link], link) is marker
                               for link in body.returns)
                counts["round_trip"] += returned
                legal = bool(_placements(spine, marker, body.container, headings, prose)
                             .intersection(note["placements"]))
                counts["placement"] += legal
                counts["complete"] += legal and returned
        if len(bodies) == 1:
            used_bodies.add(bodies[0].container)
            counts["body_text"] += 1
    result = {key: _rate(counts[key], len(notes))
              for key in ("body_text", "marker", "forward", "round_trip", "placement", "complete")}
    result["selectable_text"] = _selectable_notes(spine, notes)
    result["internal_typed_round_trip"] = _rate(internal, len(typed_markers))
    result.update(actual_markers=len(markers), actual_bodies=len(candidates),
                  unanchored_markers=sum(ref["anchor"] not in spans for ref in references.values()))
    if navigation_evidence:
        typed_forward = sum(any(_note(body.container) for body in routed.get(marker, ()))
                            for marker in typed_markers)
        result["navigation"] = {
            "typed_forward": _rate(typed_forward, len(typed_markers)),
            "typed_round_trip": result["internal_typed_round_trip"],
            "source_anchored_targets": {
                **{kind: target_evidence[kind] for kind in ("correct", "wrong", "broken", "unverified")},
                "unlocated": len(notes) - counts["marker"],
                "expected": len(notes),
            },
        }
    return result, skip


def _precedence(edges, selected):
    outgoing = defaultdict(set)
    for before, after in edges:
        outgoing[before].add(after)
    for key in selected:
        pending = list(outgoing.get(key, ()))
        seen = set()
        while pending:
            after = pending.pop()
            if after in seen:
                continue
            seen.add(after)
            pending.extend(outgoing.get(after, ()))
        yield from ((key, after) for after in seen.intersection(selected))


def _score_precedence(edges, selected, positions):
    pairs = list(_precedence(edges, selected))
    comparable = [(a, b) for a, b in pairs if a in positions and b in positions]
    return dict(_rate(sum(positions[a] < positions[b] for a, b in comparable), len(comparable)),
                eligible=len(pairs))


def _score_headings(spine, headings, expected, skip, edges):
    expected_labels = {key: _label(node["text"]) for key, node in expected.items()}
    actual_labels = {node: _label(_flat(node, skip)) for node in headings}
    left = Counter(expected_labels.values())
    right = Counter(actual_labels.values())
    left_levels = Counter((label, expected[key]["level"]) for key, label in expected_labels.items())
    right_levels = Counter((label, int(_tag(node)[1])) for node, label in actual_labels.items())
    by_label = _unique(actual_labels.items())
    unique_labels = _unique(expected_labels.items())
    matched = {key: by_label[label] for label, key in unique_labels.items() if label in by_label}
    parents, open_headings = {}, []
    for node in headings:
        while open_headings and _tag(open_headings[-1]) >= _tag(node):
            open_headings.pop()
        parents[node] = open_headings[-1] if open_headings else None
        open_headings.append(node)
    hierarchy = 0
    for key, node in matched.items():
        parent = expected[key]["parent"]
        if parent is None:
            hierarchy += parents[node] is None
        elif parent in matched:
            hierarchy += parents[node] is matched[parent]
    result = {
        "labels": _rate((left & right).total(), len(expected), len(headings)),
        "levels": _rate((left_levels & right_levels).total(), len(expected), len(headings)),
        "hierarchy": _rate(hierarchy, len(expected)),
        "order": _score_precedence(edges, expected.keys(),
                                   {key: spine.start[node] for key, node in matched.items()}),
        "unresolved_identities": sum(left[label] > 1 or right[label] > 1
                                     for label in expected_labels.values()),
    }
    return result, matched


def _heading_target(spine, address, headings, skip):
    target = spine.target(address)
    if target is None:
        return None
    for ancestor in spine.ancestors(target):
        if ancestor in headings:
            return ancestor
    for heading in headings:
        if spine.inside(heading, target):
            prefix = spine.events[spine.start[target]:spine.start[heading]]
            if not any(text.strip() and not any(spine.inside(node, item) for item in skip)
                       for node, text in prefix):
                return heading
            break
    return None


def _score_toc(spine, navigation, headings, expected, matched, skip, edges, *, navigation_evidence=False):
    visible = {key: node for key, node in expected.items() if node["toc"]}
    labels = {key: _label(node["text"]) for key, node in visible.items()}
    destinations = {node: key for key, node in matched.items() if key in visible}
    parents = {}
    for key, node in visible.items():
        parent = node["parent"]
        while parent is not None and parent not in visible:
            parent = expected[parent]["parent"]
        parents[key] = parent
    target_ids, paired, correct = [], [], {}
    resolved, wrong = 0, 0
    known_labels = set(labels.values())
    for index, (label, address, _, _) in enumerate(navigation):
        if navigation_evidence:
            resolved += spine.target(address) is not None
        heading = _heading_target(spine, address, headings, skip)
        key = destinations.get(heading)
        if key is not None:
            target_ids.append(key)
            if label == labels[key]:
                paired.append(key)
                correct.setdefault(key, []).append(index)
            elif navigation_evidence and label in known_labels:
                wrong += 1
    hierarchy = 0
    for key, indices in correct.items():
        if len(indices) != 1:
            continue
        _, _, actual_parent, _ = navigation[indices[0]]
        parent = parents[key]
        if parent is None:
            hierarchy += actual_parent is None
        elif len(correct.get(parent, [])) == 1:
            hierarchy += actual_parent == correct[parent][0]
    actual = len(navigation)
    total = len(visible)
    count_labels = (Counter(labels.values()) & Counter(row[0] for row in navigation)).total()
    result = {
        "labels": _rate(count_labels, total, actual),
        "targets": _rate(len(set(target_ids)), total, actual),
        "pairs": _rate(len(set(paired)), total, actual),
        "hierarchy": _rate(hierarchy, total),
        "order": _score_precedence(edges, visible.keys(),
                                   {key: indices[0] for key, indices in correct.items()
                                    if len(indices) == 1}),
    }
    if navigation_evidence:
        result["link_evidence"] = {"resolved_entries": resolved, "unresolved_entries": actual - resolved,
                                   "wrong_heading_targets": wrong}
    return result


def _external_links(spine, nodes):
    def pair(text, href):
        href = href.strip()
        try:
            uri = urlsplit(href)
        except ValueError:
            return None
        if uri.scheme in {"http", "https"} and uri.hostname:
            # HTTP sends an empty URL path as the root path.
            return _label(text), uri._replace(path=uri.path or "/").geturl()
        if uri.scheme == "ftp" and uri.hostname or uri.scheme in {"mailto", "tel"} and uri.path:
            return _label(text), href
        return None

    expected = Counter(link for node in nodes.values() for source in node.get("links", ())
                       if (link := pair(source["text"], source["href"])) is not None)
    actual = Counter(link for node in spine.start if _tag(node) == "a" and node.get("href")
                     if (link := pair(_value(node), node.get("href"))) is not None)
    result = {"pairs": _rate((actual & expected).total(), expected.total(), actual.total())}
    for index, key in enumerate(("labels", "uris")):
        source, epub = Counter(), Counter()
        for value, count in expected.items():
            source[value[index]] += count
        for value, count in actual.items():
            epub[value[index]] += count
        result[key] = _rate((source & epub).total(), expected.total(), actual.total())
    return result


def _unsegmented(char):
    return unicodedata.name(char, "").startswith(
        ("CJK ", "HIRAGANA ", "KATAKANA ", "THAI ", "LAO ", "KHMER ", "MYANMAR "))


def _long_span(text):
    return len(text.split()) >= 6 or sum(map(_unsegmented, text)) >= 12


def _score_order(spine, nodes, edges, skip):
    # Short labels and non-prose nodes are inadequate for anchoring reading order.
    eligible = {key: _label(node["text"]) for key, node in nodes.items()
                if node["kind"] not in {"note", "noteref", "exclude"}
                and _long_span(node["text"])}
    spans = {key: (span[0], span[-1]) for key, span in _spans(spine, eligible, skip).items()}
    eligible_edges = [(a, b) for a, b in edges if a in eligible and b in eligible]
    comparable = [(spans[a], spans[b]) for a, b in eligible_edges if a in spans and b in spans
                  and (spans[a][1] < spans[b][0] or spans[b][1] < spans[a][0])]
    matched = sum(left[1] < right[0] for left, right in comparable)
    return {"matched": matched, "comparable": len(comparable), "eligible": len(eligible_edges),
            "reference_edges": len(edges),
            "accuracy": matched / len(comparable) if comparable else None,
            "coverage": len(comparable) / len(eligible_edges) if eligible_edges else None}


def placement_order(roots, graph, rules, *, enhanced=False, confirm_interruptions=False):
    blocks = placement.text_blocks(roots.values(), lambda node: _note(node) or _noteref(node))
    return placement.resolve(graph, rules, blocks, enhanced=enhanced,
                             confirm_interruptions=confirm_interruptions)


def score_epub(epub_path, graph, *, reference_state=None, status=None, exploratory=False,
               placement_rules=None, placement_evidence=False, navigation_evidence=False,
               strict_evidence=False):
    """Return aggregate-only scoring for a validated graph and optional frozen state."""
    result = {"version": 1, "id": graph["id"]}
    pending = reference_state is not None and not reference_state["resolved"]
    if pending:
        result["deferred"] = reference_state["deferred"]
        if not exploratory:
            return dict(result, status="unresolved_reference")
    if status is not None:
        if status not in {"refused", "missing", "failed"}:
            raise ValueError("Unknown conversion status")
        return dict(result, status=status)
    try:
        roots, navigation = _read(epub_path, navigation_evidence=navigation_evidence)
    except FileNotFoundError:
        return dict(result, status="missing")
    except (BadZipFile, ET.ParseError, ValueError, TypeError, KeyError, OSError):
        return dict(result, status="unreadable_epub")
    spine = Spine(roots, unique_targets=strict_evidence)
    nodes = {node["id"]: node for node in graph["nodes"]}
    raw_headings = [node for node in spine.start if re.fullmatch(r"h[1-6]", _tag(node))]
    notes, skip = _score_notes(spine, nodes, raw_headings, navigation_evidence=navigation_evidence)
    headings = [node for node in raw_headings if not any(spine.inside(node, item) for item in skip)]
    expected = {key: node for key, node in nodes.items() if node["kind"] == "heading"}
    edges = graph["order"]
    if placement_rules is not None:
        edges, result["placement_order"] = placement_order(
            roots, graph, placement_rules, enhanced=placement_evidence,
            confirm_interruptions=strict_evidence)
    if navigation_evidence:
        result["external_links"] = _external_links(spine, nodes)
    heading_scores, matched = _score_headings(spine, headings, expected, skip, graph["order"])
    return dict(result, status="exploratory" if pending else "scored",
                notes=notes, headings=heading_scores,
                toc=_score_toc(spine, navigation, headings, expected, matched, skip, graph["order"],
                               navigation_evidence=navigation_evidence),
                main_order=_score_order(spine, nodes, edges, skip))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "pdf-root", "packs-root"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--exploratory", action="store_true")
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--epub", type=Path)
    output.add_argument("--status", choices=("refused", "missing", "failed"))
    args = parser.parse_args(argv)
    manifest = verify_frozen(args.root, args.pdf_root, args.packs_root)
    if args.id not in manifest["documents"]:
        parser.error("requested ID is outside the frozen cohort")
    graph, checksum = read(args.root / "final" / (args.id + ".json"))
    state = manifest["documents"][args.id]
    if checksum != state["final_sha256"]:
        parser.error("final graph changed after freeze verification")
    print(json.dumps(score_epub(args.epub, graph, reference_state=state, status=args.status,
                                exploratory=args.exploratory),
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
