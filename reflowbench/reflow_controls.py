"""Exercise the reflow scorers against paired EPUBs."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from copy import copy
from functools import lru_cache
from html import escape
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from . import layer_content, layer_objects, linear_tables, object_calibration, semantic_score
from .epub import _hidden, _row_cells, _tag, _value
from .fixtures import _write_epub
from .inline_math import BARRIER, MATHML, UnsupportedMath, _Opaque, _epub_bodies, _math, _stream
from .math_quality import AXES, _measure, compare
from .placement_math import compare_slot, notation_key
from .structure_check import _caption_matches, evaluate


def compact(text):
    return "".join(char for char in unicodedata.normalize("NFC", text) if not char.isspace())


def interval(node):
    return node.get("cell", node)["offset"], node.get("cell", node)["end"]


def math_axes(tokens, source):
    expected = ET.fromstring(source["mathml"])
    try:
        glyphs = _math(expected, strict=True)
    except UnsupportedMath:
        glyphs = None
    row = {"axes": dict.fromkeys(AXES)}
    _measure(row, tokens, glyphs, expected, objective=True)
    axes = row["axes"]
    if len(tokens) == 1 and isinstance(tokens[0][0], _Opaque):
        try:
            actual_glyphs = _math(tokens[0][0].node, strict=True)
        except UnsupportedMath:
            actual_glyphs = None
        if glyphs and actual_glyphs:
            axes["coverage"] = [char for char, _ in actual_glyphs] == [char for char, _ in glyphs]
            axes["structure"] = actual_glyphs == glyphs
        elif axes["structure"] is None and tokens[0][0].node.tag == expected.tag:
            # Complex native trees may require an explicit equivalence review.
            return axes
    elif row.get("dom_text_present"):
        if glyphs:
            axes["coverage"] = bool(axes["coverage"])
            axes["structure"] = bool(axes["structure"])
    elif not tokens:
        axes["coverage"] = axes["structure"] = False
    return axes


def _prose_pieces(text, equations, *, normalize=compact):
    pieces = []
    cursor = 0
    for equation in equations:
        start, end = interval(equation)
        pieces.append(normalize(text[cursor:start]))
        cursor = end
    return (*pieces, normalize(text[cursor:]))


def _caption_texts(text, equations):
    """Keep equation offsets while allowing a separate terminal DOI line."""
    footer = re.search(r"\r?\n[ \t]*https://(?:dx\.)?doi\.org/10\.\d{4,9}/[^\s<>]+[ \t]*(?:\r?\n)?\Z",
                       text)
    if footer is not None and all(interval(eq)[1] <= footer.start() for eq in equations):
        return text, text[:footer.start()]
    return (text,)


def _caption_slots(titles, equations, element):
    match = align_slots(titles[0], equations, element, objective=True)
    if match is not None or len(titles) == 1:
        return match
    tokens = list(_stream(element, identify=True))
    value = "".join(char for char, _ in tokens)
    link = re.search(r"https?://[^\s<>\ufffc]+\s*\Z", value)
    if link is not None:
        end = link.start()
        preceding = value[:end]
        boundary = len(preceding.rstrip())
        if ("\n" not in preceding[boundary:] and
            (not boundary or not isinstance(tokens[boundary - 1][0], _Opaque)
             or _tag(tokens[boundary - 1][0].node) != "br")):
            return None
        tokens = tokens[:boundary]
    return align_slots(titles[-1], equations, None, objective=True, tokens=tokens)


def _flat_words(tokens):
    words = []
    word = []
    for char, roles in tokens:
        if char.isspace() or isinstance(char, _Opaque) and _tag(char.node) == "br":
            if word:
                words.append(word)
                word = []
        else:
            word.append((char, roles))
    if word:
        words.append(word)
    return words


def _flat_key(tokens):
    return unicodedata.normalize("NFKC", "".join(char for char, _ in tokens))


def _flat_rows(source, content):
    """Locate whitespace-delimited cells using a column header and distinct row keys."""
    rows = source["rows"]
    first = next((index for index, row in enumerate(rows)
                  if len(row) >= 2 and all(cell.get("role") == "cell" for cell in row[1:])), len(rows))
    data = rows[first:]
    if first == 0 or len(data) < 2:
        return {}
    width = len(data[0])
    if any(len(row) != width or any(cell.get("colspan", 1) != 1 or cell.get("rowspan", 1) != 1
                                    for cell in row) for row in data):
        return {}
    headers = rows[first - 1]
    if len(headers) not in (width, width - 1):
        return {}
    column_keys = [unicodedata.normalize("NFKC", cell["text"]) for cell in headers[-(width - 1):]]
    row_keys = [unicodedata.normalize("NFKC", row[0]["text"]) for row in data]
    if (len(set(column_keys)) != len(column_keys) or len(set(row_keys)) != len(row_keys)
        or any(not key or len(key.split()) != 1 for key in column_keys + row_keys)):
        return {}
    words = [_flat_words(tokens) for tokens in content]
    keys = [list(map(_flat_key, line)) for line in words]
    positions = defaultdict(list)
    for line_no, line in enumerate(keys):
        for index, key in enumerate(line):
            if key in row_keys:
                positions[key].append((line_no, index))
    if any(len(positions[key]) > 1 for key in row_keys):
        return {}
    located = [(i, positions[key][0]) for i, key in enumerate(row_keys) if positions[key]]
    ordered = [position for _, position in located]
    if len(ordered) < 2 or ordered != sorted(ordered):
        return {}
    header_end, within = ordered[0]
    heading = [*keys[:header_end], keys[header_end][:within]]
    if sum(line[i:i + len(column_keys)] == column_keys
           for line in heading for i in range(len(line))) != 1:
        return {}
    result = {}
    for i, (row_index, (line_no, start)) in enumerate(located):
        stop = len(keys[line_no])
        if i + 1 < len(ordered) and ordered[i + 1][0] == line_no:
            stop = ordered[i + 1][1]
        # Within a whitespace-delimited run, score rows whose source cells
        # can each occupy one field without treating internal spaces as cuts.
        row = words[line_no][start:stop]
        if (len(row) != width or any(len(cell["text"].split()) != 1 for cell in data[row_index])
            or any(char == BARRIER and (len(field) != 1 or not isinstance(char, _Opaque)
                                        or char.node.tag != MATHML + "math")
                   for field in row for char, _ in field)):
            continue
        for col, tokens in enumerate(row):
            result[first + row_index, col] = tokens
    return result


def _flattened_tables(nodes, grouped, roots, parents):
    """Find paragraph tables between a unique numbered caption and its DOI marker."""
    candidates, markers = defaultdict(list), defaultdict(list)
    numbered = re.compile(r"^((?:Table|Fig(?:ure)?)\s+\d+\.)\s")
    for paragraph in roots["p"]:
        value = _value(paragraph)
        if match := numbered.match(value):
            candidates[match[1]].append(paragraph)
        elif value.startswith("https://doi.org/"):
            markers[value].append(paragraph)
    cells, captions = {}, {}
    for source in nodes.values():
        if (source["kind"] != "table" or not source.get("rows") or len(source.get("captions", ())) != 1
            or any(not isinstance(row, list) or not row or
                   any(not isinstance(cell, dict) or not isinstance(cell.get("text"), str) for cell in row)
                   for row in source["rows"])):
            continue
        caption_id = source["captions"][0]
        caption = nodes.get(caption_id)
        if caption is None or not isinstance(caption.get("text"), str):
            continue
        equations = sorted(grouped.get((caption_id, None), ()), key=interval)
        titles = _caption_texts(caption["text"], equations)
        label = numbered.match(titles[-1])
        if len(titles) != 2 or label is None:
            continue
        choices = candidates[label[1]]
        links = markers[titles[0][len(titles[-1]):].strip()]
        if len(choices) != 1 or len(links) != 1:
            continue
        start, end = choices[0], links[0]
        parent = parents.get(start)
        if parent is None or parents.get(end) is not parent:
            continue
        ancestor = parent
        while ancestor is not None and _tag(ancestor) not in {"table", "figure"} and ancestor.get("role") not in {"table", "figure"}:
            ancestor = parents.get(ancestor)
        if ancestor is not None:
            continue
        siblings = list(parent)
        region = siblings[siblings.index(start) + 1:siblings.index(end)]
        if not region or any(_hidden(node) or _tag(node) != "p" or numbered.match(_value(node))
                             or _value(node).startswith("https://") for node in region):
            continue
        if any(_tag(child) in {"img", "svg", "table", "figure"} for node in (start, *region) for child in node.iter()):
            continue
        tokens = list(_stream(start, identify=True))
        matches = []
        header_prefixes = set()
        running = ""
        for cell in source["rows"][0]:
            running += compact(unicodedata.normalize("NFKC", cell["text"]))
            if len(running) >= 2:
                header_prefixes.add(running)
        cuts = [len(tokens)]
        suffix = ""
        longest = max(map(len, header_prefixes), default=0)
        for cut in range(len(tokens) - 1, 0, -1):
            char = tokens[cut][0]
            if char.isspace() or isinstance(char, _Opaque) and _tag(char.node) == "br":
                if not tokens[cut - 1][0].isspace() and unicodedata.normalize("NFKC", suffix) in header_prefixes:
                    cuts.append(cut)
            else:
                suffix = char + suffix
                if len(suffix) > longest:
                    break
        for cut in cuts:
            match = align_slots(titles[-1], equations, None, objective=True, tokens=tokens[:cut])
            if match is not None:
                matches.append((match, tokens[cut:]))
        if len(matches) == 1:
            match, trailer = matches[0]
            captions[caption_id] = match
            content = [trailer, *(list(_stream(node, identify=True)) for node in region)]
            cells[source["id"]] = _flat_rows(source, content)
    return cells, captions


def _top_level_commas(tokens):
    closers = {"(": ")", "[": "]", "{": "}"}
    stack, commas = [], 0
    for char, roles in tokens:
        if char == BARRIER:
            return None
        if roles:
            continue
        if char in closers:
            stack.append(closers[char])
        elif char in closers.values():
            if not stack or stack.pop() != char:
                return None
        elif char == "," and not stack:
            commas += 1
    return commas if not stack else None


def align_slots(text, equations, element, *, objective=False, tokens=None):
    """Resolve constrained gaps while preserving source span and DOM positions."""
    if tokens is None:
        tokens = list(_stream(element, identify=True))
    stream = []
    word_breaks = {0}
    for char, roles in tokens:
        if char.isspace() or isinstance(char, _Opaque) and _tag(char.node) == "br":
            word_breaks.add(len(stream))
        else:
            stream.append((char, roles))
    word_breaks.add(len(stream))
    observed = "".join(char for char, _ in stream)
    measure = compare_slot if objective else math_axes
    native_positions = {position for position, (char, _) in enumerate(stream)
                        if isinstance(char, _Opaque) and char.node.tag == MATHML + "math"}
    explicit_slots = objective and len(native_positions) == len(equations)
    pieces = _prose_pieces(text, equations)
    comma_counts, trailing_words = {}, {}
    if objective and not explicit_slots:
        for i, equation in enumerate(equations):
            if ((i > 0 and not pieces[i]) or (i + 1 < len(equations) and not pieces[i + 1])):
                start, end = interval(equation)
                literal = compact(text[start:end])
                if literal.endswith(",") and (count := _top_level_commas((c, ()) for c in literal)):
                    comma_counts[i] = count
                if i + 1 < len(equations) and not pieces[i + 1]:
                    word = re.search(r"\s+([^\W\d_]{2,})\Z", text[start:end])
                    if word:
                        leaves = [item for item in ET.fromstring(equation["mathml"]).iter() if not len(item)]
                        if leaves and leaves[-1].tag == MATHML + "mtext" and leaves[-1].text == word[1]:
                            trailing_words[i] = word[1]

    @lru_cache(maxsize=None)
    def match(slot, cursor):
        piece = pieces[slot]
        if not observed.startswith(piece, cursor):
            return -1, ()
        cursor += len(piece)
        if slot == len(equations):
            return (0, ((),)) if cursor == len(stream) else (-1, ())
        length = len(compact(equations[slot]["text"]))
        best, paths = -1, []
        for stop in range(cursor, min(len(stream), cursor + max(16, length * 2)) + 1):
            if explicit_slots and (stop != cursor + 1 or cursor not in native_positions):
                continue
            if not observed.startswith(pieces[slot + 1], stop):
                continue
            if slot in comma_counts and (
                stop == cursor or stream[stop - 1] != (",", ())
                or _top_level_commas(stream[cursor:stop]) != comma_counts[slot]
            ):
                continue
            if slot in trailing_words:
                word = trailing_words[slot]
                if (stop - len(word) < cursor or stop - len(word) not in word_breaks or stop not in word_breaks
                    or observed[stop - len(word):stop] != word or any(roles for _, roles in stream[stop - len(word):stop])):
                    continue
            if any(char == BARRIER and not isinstance(char, _Opaque) for char, _ in stream[cursor:stop]):
                continue
            score, tails = match(slot + 1, stop)
            if score < 0:
                continue
            if not objective:
                axes = measure(stream[cursor:stop], equations[slot])
                score += 2 * int(axes["structure"] is True) + int(axes["coverage"] is True)
            if score > best:
                best, paths = score, []
            if score == best:
                paths.extend(((cursor, stop), *tail) for tail in tails)
                paths = paths[:2]
                if objective and len(paths) == 2:
                    break
        return best, tuple(paths)

    _, paths = match(0, 0)
    if len(paths) != 1:
        return None
    results = []
    for equation, (start, end) in zip(equations, paths[0]):
        axes = measure(stream[start:end], equation)
        results.append({"placement": bool(end > start), **{key: axes[key] for key in ("coverage", "structure")}})
    return results


def _prose_runs(parent, *, strict=False):
    """Yield sibling paragraphs without crossing a non-paragraph element."""
    run = []
    for child in parent:
        if _hidden(child) and not strict:
            continue
        if _tag(child) == "p" and not _hidden(child):
            run.append(child)
            if not strict or not (child.tail or "").strip():
                continue
        if run:
            yield run
            run = []
        if _tag(child) not in {"p", "aside", "figure", "figcaption", "table", "caption"} and not _hidden(child):
            yield from _prose_runs(child, strict=strict)
    if run:
        yield run


def _prose_window(run, *, styled=False):
    tokens, breaks = [], []
    styles = frozenset() if styled else None
    for paragraph in run:
        if tokens:
            if tokens[-1][0] != " ":
                tokens.append((" ", ()))
            breaks.append(len(tokens) - 1)
        for char, roles in _stream(paragraph, identify=True, styles=styles):
            if char == "\N{SOFT HYPHEN}":
                continue
            if char.isspace() or isinstance(char, _Opaque) and _tag(char.node) == "br":
                if tokens and tokens[-1][0] != " ":
                    tokens.append((" ", ()))
            else:
                tokens.append((char, roles))
    return "".join(char for char, _ in tokens), tokens, breaks


def _phrase(text, *, left):
    text = " ".join(text.split())
    words = list(re.finditer(r"[^\W\d_]+", text))
    if len(words) > 6:
        text = text[words[-6].start():] if left else text[:words[5].end()]
        words = list(re.finditer(r"[^\W\d_]+", text))
    if sum(len(word[0]) >= 2 for word in words) >= 2 and len(compact(text)) >= 12:
        return text


def _context_pairs(title, equations):
    cursor = 0
    for index, equation in enumerate(equations):
        start, end = interval(equation)
        following = interval(equations[index + 1])[0] if index + 1 < len(equations) else len(title)
        yield _phrase(title[cursor:start], left=True), _phrase(title[end:following], left=False)
        cursor = end


def _phrase_hits(phrase, text, tokens):
    pattern = re.compile(
        (r"(?<!\w)" if phrase[0].isalnum() else "") + re.escape(phrase)
        + (r"(?!\w)" if phrase[-1].isalnum() else "")
    )
    return [(hit.start(), hit.end()) for hit in pattern.finditer(text)
            if all(not roles for _, roles in tokens[hit.start():hit.end()])]


def _locate_prose_slot(windows, left, right, length):
    matches = []
    for index, (text, tokens, breaks) in enumerate(windows):
        for left_start, start in _phrase_hits(left, text, tokens):
            for end, right_end in _phrase_hits(right, text, tokens):
                if (not 0 <= end - start <= max(24, length * 3)
                    or sum(left_start < offset < right_end for offset in breaks) > 2):
                    continue
                matches.append((index, start, end, tokens[start:end]))
                if len(matches) > 1:
                    return None
    if matches:
        index, start, end, tokens = matches[0]
        gap = [(char, roles) for char, roles in tokens if not char.isspace()]
        opaque = [char for char, _ in gap if char == BARRIER]
        if not opaque or (len(gap) == 1 and isinstance(opaque[0], _Opaque)
                          and opaque[0].node.tag == MATHML + "math"):
            return index, start, end, gap


def _exact_prose_windows(bodies, anchors):
    """Index full sibling paragraph sequences by their exact prose and native math slots."""
    contexts = defaultdict(list)
    for anchor, equations in anchors:
        pieces = _prose_pieces(anchor["text"], equations)
        if any(pieces):
            contexts[BARRIER.join(pieces)].append((anchor, equations))
    if not contexts:
        return {}
    keys = sorted(contexts)
    longest = max(map(len, keys))
    matches = defaultdict(list)
    for body in bodies:
        for run in _prose_runs(body, strict=True):
            paragraphs = []
            for paragraph in run:
                tokens = list(_stream(paragraph, identify=True))
                significant = [char for char, _ in tokens if not char.isspace()
                               and not (isinstance(char, _Opaque) and _tag(char.node) == "br")]
                usable = significant and all(
                    char != BARRIER or isinstance(char, _Opaque) and char.node.tag == MATHML + "math"
                    for char in significant
                )
                paragraphs.append(("".join(significant) if usable else "", tokens))
            for start in range(len(run)):
                key = ""
                for end in range(start, len(run)):
                    part = paragraphs[end][0]
                    if not part or len(key) + len(part) > longest:
                        break
                    key += part
                    candidate = bisect_left(keys, key)
                    if candidate == len(keys) or not keys[candidate].startswith(key):
                        break
                    if keys[candidate] == key and len(matches[key]) < 2:
                        matches[key].append((run[start:end + 1], paragraphs[start:end + 1]))

    unique = [(*contexts[key][0], *found[0]) for key, found in matches.items()
              if len(found) == len(contexts[key]) == 1]
    claims = Counter(paragraph for _, _, run, _ in unique for paragraph in run)
    results = {}
    for anchor, equations, run, paragraphs in unique:
        if len(run) < 2 or any(claims[paragraph] != 1 for paragraph in run):
            continue
        tokens = []
        for _, paragraph_tokens in paragraphs:
            if tokens:
                tokens.append((" ", ()))
            tokens.extend(paragraph_tokens)
        match = align_slots(anchor["text"], equations, None, objective=True, tokens=tokens)
        if match is not None:
            results.update((equation["id"], verdict) for equation, verdict in zip(equations, match))
    return results


def _wrapped_piece(piece):
    """Match literal prose, recovering a word divided at a physical paragraph edge."""
    parts = re.findall(r"[^\W\d_]+| +|.", piece)
    return re.compile("".join(
        r"[ \n]" if part == " " else
        r"(?:-?\n)?".join(map(re.escape, part)) if part.isalpha() else
        re.escape(part) for part in parts
    ))


def _text_window_paths(text, start, pieces, patterns, boundaries):
    """Enumerate up to two different placements using prose and paragraph edges alone."""
    @lru_cache(maxsize=None)
    def paths(index, position):
        found = patterns[index].match(text, position)
        if found is None:
            return ()
        end = found.end()
        if index == len(pieces) - 1:
            return ((end, ()),) if end in boundaries else ()
        line_end = text.find("\n", end)
        if line_end == -1:
            line_end = len(text)
        left_space = pieces[index].endswith(" ")
        right_space = pieces[index + 1].startswith(" ")
        slots = []
        for stop in range(end, line_end + 1):
            if (left_space and (stop == end or text[end] != " ")
                or right_space and (stop == end or text[stop - 1] != " ")):
                continue
            for finish, tail in paths(index + 1, stop):
                slots.append((finish, ((end, stop), *tail)))
                if len(slots) == 2:
                    return tuple(slots)
        return tuple(slots)

    return paths(0, start)


def _text_prose_windows(bodies, anchors):
    """Locate textual formula gaps only within a unique whole prose paragraph."""
    contexts = defaultdict(list)
    for anchor, equations in anchors:
        pieces = _prose_pieces(anchor["text"], equations, normalize=lambda part: re.sub(
            r"\s+", " ", unicodedata.normalize("NFC", part)))
        if all(piece.strip() for piece in pieces) and _phrase(pieces[0], left=True) and _phrase(pieces[-1], left=False):
            contexts[tuple(map(compact, pieces))].append((pieces, equations))
    templates = [(context, pieces, equations, tuple(_wrapped_piece(piece.strip()) for piece in pieces))
                 for context, entries in contexts.items() for pieces, equations in entries]
    matches = defaultdict(list)
    claims = Counter()
    for body in bodies:
        for run in _prose_runs(body, strict=True):
            # Keep empty and opaque paragraphs as physical boundaries.
            tokens, starts, boundaries = [], [], set()
            for paragraph in run:
                value, part, _ = _prose_window([paragraph])
                starts.append(len(tokens))
                tokens.extend(part[:len(value.rstrip())] or [(BARRIER, ())])
                boundaries.add(len(tokens))
                tokens.append(("\n", ()))
            text = "".join(char for char, _ in tokens)
            for context, pieces, equations, patterns in templates:
                for index, start in enumerate(starts):
                    if not patterns[0].match(text, start):
                        continue
                    for end, slots in _text_window_paths(text, start, pieces, patterns, boundaries):
                        paragraphs = run[index:bisect_left(starts, end)]
                        claims.update(paragraphs)
                        if len(matches[context]) < 2:
                            matches[context].append((equations, paragraphs, [
                                [(char, roles) for char, roles in tokens[low:high] if not char.isspace()]
                                for low, high in slots
                            ]))
    results = {}
    for context, found in matches.items():
        if len(found) != 1 or len(contexts[context]) != 1:
            continue
        equations, paragraphs, gaps = found[0]
        if all(claims[paragraph] == 1 for paragraph in paragraphs):
            for equation, gap in zip(equations, gaps):
                if (len(gap) <= max(24, len(compact(equation["text"])) * 3)
                    and all(char != BARRIER for char, _ in gap)):
                    results[equation["id"]] = {"placement": bool(gap), **compare_slot(gap, equation)}
    return results


def table_identity_text(text):
    return compact(text).translate(str.maketrans({"–": "−", "—": "−", "-": "−"}))


def _partition_rows(rows, is_section):
    core, sections = [], defaultdict(list)
    for index, row in enumerate(rows):
        if is_section(row):
            sections[len(core)].append((index, row))
        else:
            core.append((index, row))
    return core, sections


def _section_cells(source, output):
    """Map physical positions when a full-width divider becomes a padded row."""
    width = max(sum(cell["colspan"] for cell in row) for row in source)
    before, source_sections = _partition_rows(source, lambda row: len(row) == 1
                                              and row[0]["colspan"] == width > 1
                                              and row[0]["rowspan"] == 1)
    if not source_sections:
        return {}
    after, output_sections = _partition_rows(output, lambda row: len(row) == 1
                                            or bool(row and _value(row[0])
                                                    and all(not _value(cell) for cell in row[1:])))
    if len(before) != len(after):
        return {}
    result = {}
    for (index, row), (_, cells) in zip(before, after):
        if [(str(cell["rowspan"]), str(cell["colspan"])) for cell in row] != [
            (cell.get("rowspan", "1"), cell.get("colspan", "1")) for cell in cells
        ]:
            return {}
        result.update({(index, col): cell for col, cell in enumerate(cells)})
    for position, section in source_sections.items():
        candidates = output_sections[position]
        if len(section) == len(candidates) == 1:
            result[section[0][0], 0] = candidates[0][1][0]
    return result


def _merged_cell_scores(anchor, mapped, grouped):
    """Detect intact math from a divider and the next header fused into one cell."""
    rows = anchor["rows"]
    width = max(sum(cell["colspan"] for cell in row) for row in rows)
    results = {}
    for r, row in enumerate(rows[:-1]):
        current, following = (r, 0), (r + 1, 0)
        if (len(row) != 1 or row[0]["colspan"] != width or width <= 1 or current in mapped
            or following not in mapped or _tag(mapped[following]) != "th"):
            continue
        leading = sorted(grouped.get((anchor["id"], current), ()), key=interval)
        trailing = sorted(grouped.get((anchor["id"], following), ()), key=interval)
        if not leading or not trailing:
            continue
        tokens = list(_stream(mapped[following], identify=True))
        splits = []
        for i in range(1, len(tokens) - 1):
            if not tokens[i][0].isspace() or tokens[i - 1][0].isspace():
                continue
            before = align_slots(row[0]["text"], leading, None, objective=True, tokens=tokens[:i])
            after = align_slots(rows[r + 1][0]["text"], trailing, None, objective=True, tokens=tokens[i:])
            if before and after and all(result["structure"] is True for result in before + after):
                splits.append(before + after)
        if len(splits) == 1:
            for equation, verdict in zip(leading + trailing, splits[0]):
                results[equation["id"]] = {**verdict, "placement": False}
    return results


def locate_table(anchor, nodes, roots, parents, unique_cells, *, objective=False):
    """Match a table with intact row/column spans and grounded identity."""
    source = anchor["rows"]
    shape = [[(str(cell["rowspan"]), str(cell["colspan"])) for cell in row] for row in source]
    exact, supported = [], []
    for table in roots["table"]:
        rows = list(_row_cells(table))
        if [[(cell.get("rowspan", "1"), cell.get("colspan", "1")) for cell in row]
             for row in rows] == shape:
            cells = {(r, c): cell for r, row in enumerate(rows) for c, cell in enumerate(row)}
        elif objective:
            cells = _section_cells(source, rows)
        else:
            cells = {}
        if not cells:
            continue
        neighbors = [child for child in table if _tag(child) == "caption"]
        parent = parents.get(table)
        if parent is not None:
            siblings = [node for node in parent if not _hidden(node)]
            position = siblings.index(table)
            neighbors.extend(node for node in siblings[max(0, position - 1):position + 2]
                             if _tag(node) in {"p", "figcaption"})
        owners = {node["id"] for node in nodes.values() if node["kind"] == "table"
                  and any(_caption_matches({"caption": nodes[key]["text"]}, _value(child))
                          for key in node.get("captions", []) for child in neighbors)}
        actual = {position: table_identity_text(_value(cell)) for position, cell in cells.items()}
        other_hits = Counter(unique_cells[key] for row in rows
                             for key in {table_identity_text(_value(cell)) for cell in row}
                             if key in unique_cells)
        if owners - {anchor["id"]} or any(key != anchor["id"] and count >= 2
                                         for key, count in other_hits.items()):
            continue
        if table.get("id") == anchor["id"] or anchor["id"] in owners:
            exact.append(cells if objective else rows)
            continue
        hits = {key for r, row in enumerate(source) for c, cell in enumerate(row)
                if (key := table_identity_text(cell["text"])) in unique_cells and key == actual.get((r, c))}
        if len(hits) >= 2:
            supported.append(cells if objective else rows)
    matches = exact or supported
    return matches[0] if len(matches) == 1 else None


def _card_cells(spine, nodes):
    """Map card values only when both row identity and column labels agree."""
    oc = object_calibration
    cards = {}
    for node in spine.path:
        provenance = {}
        rows = oc._card_rows(node, spine, provenance)
        if rows:
            cards[node] = rows, provenance
    if not cards:
        return {}
    inventories = {node: [[oc.Cell(value) for value, _, _ in row] for row in rows]
                   for node, (rows, _) in cards.items()}
    captions = {node: oc._caption_key(_value(node)) for node in spine.path
                if _tag(node) in {"caption", "figcaption", "p", "div"}}
    matches, layouts = {}, {}
    for source in nodes.values():
        if source["kind"] != "table":
            continue
        rows = oc._source_rows(source)
        expected = {oc._caption_key(nodes[key]["text"]) for key in source.get("captions", ())}
        matches[source["id"]] = oc._unique_best({
            card: oc._table_identity(source, expected, rows, card, oc._owner(card, spine),
                                     spine, captions, inventory)
            for card, inventory in inventories.items()
        })
        layouts[source["id"]] = rows, oc._layout(rows)
    claims = Counter(matches.values())
    results = {}
    for identifier, card in matches.items():
        if card is None or claims[card] != 1:
            continue
        rows, grid = layouts[identifier]
        shown, provenance = cards[card]
        sources = [[(x, cell) for (row, x), cell in grid.items()
                    if row == y and cell.role in {"", "row-header"}]
                   for y in range(len(rows))]
        active = [(y, row) for y, row in enumerate(sources) if row and row[0][0] == 0
                  and any(not cell.role for _, cell in row[1:])]
        if len(active) != len(shown):
            continue
        physical = {id(cell): (y, x) for y, row in enumerate(rows) for x, cell in enumerate(row)}
        rendered = [[node for node in row if node in provenance] for row in card if row in spine.path]
        cells = {}
        for (y, row), displayed, elements in zip(active, shown, rendered):
            if (len(row) != len(displayed) or len(elements) + 1 != len(row)
                or row[0][1].text != displayed[0][0]):
                continue
            headers = [{position for position in oc._headers(grid, (y, x))
                        if position[0] < y} for x, _ in row[1:]]
            leaf = [{grid[position].text for position in positions
                     if position[0] == max(h[0] for h in positions)} for positions in headers]
            leaf_counts = Counter(label for labels in leaf for label in labels)
            for col, ((x, cell), (_, labels, _), element) in enumerate(zip(row[1:], displayed[1:], elements)):
                known_labels = {grid[position].text for position in headers[col]}
                label, _, title = provenance[element]
                value = copy(element)
                if label is not None:
                    value.remove(label)
                    value.text = (value.text or "") + (label.tail or "")
                tokens = list(_stream(value, identify=True))
                if title:
                    separator = next((i for i, (char, roles) in enumerate(tokens)
                                      if char == "·" and not roles), None)
                    if separator is None:
                        continue
                    if x == row[1][0]:
                        cells[physical[id(row[0][1])]] = tokens[:separator]
                    tokens = tokens[separator + 1:]
                if (leaf[col] <= set(labels) <= known_labels
                    and any(leaf_counts[label] == 1 for label in leaf[col])):
                    cells[physical[id(cell)]] = tokens
        results[identifier] = cells
    return results


def score_placements(epub_path, effective_graph, *, objective=False, exact_prose_windows=False,
                     text_prose_windows=False):
    """Score effective inline spans against exact prose/caption or table-cell locations."""
    nodes = {row["id"]: row for row in effective_graph["nodes"]}
    grouped = defaultdict(list)
    for node in nodes.values():
        if node["kind"] == "inline-math" and {"offset", "end"} <= node.keys() and node.get("mathml") and node.get("anchor") in nodes:
            cell = node.get("cell")
            grouped[(node["anchor"], None if cell is None else (cell["row"], cell["col"]))].append(node)
    if not grouped:
        return {}
    chapters = list(_epub_bodies(epub_path))
    bodies = [body for _, body in chapters]
    roots, parents = defaultdict(list), {}

    def index(element):
        if not _hidden(element):
            roots[_tag(element)].append(element)
            for child in element:
                parents[child] = element
                index(child)

    for body in bodies:
        index(body)
    source_cells = defaultdict(list)
    for node in nodes.values():
        if node["kind"] == "table":
            for row in node.get("rows", []):
                if isinstance(row, list):
                    for cell in row:
                        if isinstance(cell, dict) and isinstance(cell.get("text"), str):
                            source_cells[table_identity_text(cell["text"])].append(node["id"])
    unique_cells = {text: owners[0] for text, owners in source_cells.items()
                    if len(owners) == 1 and len(text) >= 3}

    @lru_cache(maxsize=None)
    def table_rows(anchor_id):
        return locate_table(nodes[anchor_id], nodes, roots, parents, unique_cells, objective=objective)

    @lru_cache(maxsize=None)
    def merged_cells(anchor_id):
        return _merged_cell_scores(nodes[anchor_id], table_rows(anchor_id), grouped)

    @lru_cache(maxsize=None)
    def semantic_spine():
        roots_by_path = dict(chapters)
        return semantic_score.Spine(roots_by_path) if len(roots_by_path) == len(chapters) else None

    @lru_cache(maxsize=None)
    def card_cells():
        spine = semantic_spine()
        return _card_cells(spine, nodes) if spine is not None else {}

    @lru_cache(maxsize=None)
    def linear_cells():
        spine = semantic_spine()
        return linear_tables.locate(spine, effective_graph) if spine is not None else {}

    @lru_cache(maxsize=None)
    def flattened():
        return _flattened_tables(nodes, grouped, roots, parents)

    def profile(anchor, equations):
        return (anchor["text"], tuple((*interval(eq), notation_key(eq["mathml"])) for eq in equations))

    repetitions, contexts_by_prose, caption_contexts = Counter(), Counter(), Counter()
    caption_titles = {}
    if objective:
        for (anchor_id, cell), equations in grouped.items():
            if cell is None and nodes[anchor_id]["kind"] == "paragraph":
                equations.sort(key=interval)
                repetitions[profile(nodes[anchor_id], equations)] += 1
                contexts_by_prose[_prose_pieces(nodes[anchor_id]["text"], equations)] += 1
            elif cell is None and nodes[anchor_id]["kind"] == "caption":
                equations.sort(key=interval)
                titles = _caption_texts(nodes[anchor_id]["text"], equations)
                context = _prose_pieces(titles[-1], equations)
                caption_titles[anchor_id] = titles, context
                caption_contexts[context] += 1

    results = {}
    pending = set()
    contexts = {}
    prose_anchors = []
    for (anchor_id, cell), equations in grouped.items():
        anchor = nodes[anchor_id]
        equations.sort(key=interval)
        if cell is None:
            title = anchor.get("text", "")
            tags = ("caption", "figcaption", "p") if anchor["kind"] == "caption" else ("p", "li", "blockquote")
            candidates = [element for tag in tags for element in roots[tag]]
        else:
            row, col = cell
            title = anchor["rows"][row][col]["text"]
            rows = table_rows(anchor_id)
            if objective:
                candidates = [rows[cell]] if rows is not None and cell in rows else []
            else:
                candidates = [rows[row][col]] if rows is not None else []
        if anchor_id in caption_titles:
            titles, context = caption_titles[anchor_id]
            if caption_contexts[context] > 1:
                titles = titles[:1]
            matches = [matched for element in candidates
                       if (matched := _caption_slots(titles, equations, element)) is not None]
            if not matches and caption_contexts[context] == 1:
                if (matched := flattened()[1].get(anchor_id)) is not None:
                    matches = [matched]
        else:
            matches = [matched for element in candidates
                       if (matched := align_slots(title, equations, element, objective=objective)) is not None]
        if objective and cell is not None and rows is None:
            tokens = card_cells().get(anchor_id, {}).get(cell)
            if tokens is not None:
                candidates = [None]
                matched = align_slots(title, equations, None, objective=True, tokens=tokens)
                matches = [matched] if matched is not None else []
            else:
                segments = linear_cells().get(anchor_id, {}).get(cell, ())
                if len(segments) == 1:
                    candidates = [segments[0]]
                    matched = align_slots(title, equations, segments[0], objective=True)
                    matches = [matched] if matched is not None else []
                elif not segments:
                    tokens = flattened()[0].get(anchor_id, {}).get(cell)
                    if tokens is not None:
                        matched = align_slots(title, equations, None, objective=True, tokens=tokens)
                        matches = [matched] if matched is not None else []
        fallback = {"placement": None, "coverage": None, "structure": None}
        if not matches and cell is not None and candidates:
            fallback = dict.fromkeys(fallback, False)
        unique = len(matches) == 1
        if objective and cell is None and anchor["kind"] == "paragraph":
            count = repetitions[profile(anchor, equations)]
            if contexts_by_prose[_prose_pieces(title, equations)] != count:
                unique = False
            elif count > 1:
                # Indistinguishable obligations may share a verdict only when
                # every occurrence is independently found and has that verdict.
                unique = len(matches) == count and all(match == matches[0] for match in matches[1:])
        for index, equation in enumerate(equations):
            results[equation["id"]] = matches[0][index] if unique else fallback.copy()
        if objective and cell is not None and rows is not None:
            for equation in equations:
                if equation["id"] in merged_cells(anchor_id):
                    results[equation["id"]] = merged_cells(anchor_id)[equation["id"]]
        if objective and cell is None and anchor["kind"] == "paragraph":
            if exact_prose_windows or text_prose_windows:
                prose_anchors.append((anchor, equations))
            for equation, context in zip(equations, _context_pairs(title, equations)):
                if all(context):
                    contexts[equation["id"]] = context
                    if not matches:
                        pending.add(equation["id"])
    if pending:
        context_counts = Counter(contexts.values())
        windows = [_prose_window(run) for body in bodies for run in _prose_runs(body)]
        located = {}
        for key, context in contexts.items():
            if context_counts[context] == 1:
                slot = _locate_prose_slot(windows, *context, len(compact(nodes[key]["text"])))
                if slot is not None:
                    located[key] = slot
        for key, (index, start, end, gap) in located.items():
            if key in pending and not any(other != key and other_index == index
                       and (max(start, other_start) < min(end, other_end)
                            or (start, end) == (other_start, other_end))
                       for other, (other_index, other_start, other_end, _) in located.items()):
                results[key] = {"placement": bool(gap), **compare_slot(gap, nodes[key])}
    for enabled, locate in ((exact_prose_windows, _exact_prose_windows),
                            (text_prose_windows, _text_prose_windows)):
        if enabled and prose_anchors:
            for key, verdict in locate(bodies, prose_anchors).items():
                if all(value is None for value in results[key].values()):
                    results[key] = verdict
    return results


PAGE = '<h1 id="title">Field notes</h1>'
GATE = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24">'
        '<path d="M3 3v18m6-18v18m6-18v18m6-18v18" stroke="black"/></svg>')
MATH = '<math xmlns="http://www.w3.org/1998/Math/MathML">{}</math>'


def write_epub(path, html):
    _write_epub(path, ("reflow-controls", None, ["en"], None, "ltr", None, [("title", "Field notes")]))
    with ZipFile(path) as archive:
        members = [(entry, archive.read(entry)) for entry in archive.infolist()]
    with ZipFile(path, "w") as archive:
        for entry, data in members:
            if entry.filename == "content.xhtml":
                data = data.decode().replace(PAGE, html).replace("<body>", '<body id="body">').encode()
            elif entry.filename == "nav.xhtml" and 'id="title"' not in html:
                data = data.replace(b'#title"', b'#body"')
            elif entry.filename == "book.opf":
                if "http://www.w3.org/1998/Math/MathML" in html:
                    data = data.replace(b'href="content.xhtml"', b'href="content.xhtml" properties="mathml"')
                if 'src="gate.svg"' in html:
                    data = data.replace(b'</manifest>', b'<item id="gate" href="gate.svg" media-type="image/svg+xml"/></manifest>')
            archive.writestr(entry, data)
        if 'src="gate.svg"' in html:
            archive.writestr("gate.svg", GATE)


def content_counts(path, nodes):
    policies = {row["id"]: {"occurrences": 1, "severity": "major",
                            "transforms": ["unicode-normalization"], "representations": ["text"]}
                for row in nodes}
    rows, exclusions, unavailable = layer_content.obligations({"nodes": nodes}, policies)
    if unavailable or len(rows) != len(nodes):
        raise ValueError("Control requested unsupported text")
    counts = layer_content.score_epub(path, rows, exclusions)["licensed"]["by_severity"]["major"]
    return [counts[key] for key in ("matched", "missing", "surplus_candidates")]


def run_controls(root: Path | None = None, *, objective_math=False):
    """Run paired synthetic controls and optional private corrected-graph controls."""
    checks = []
    with TemporaryDirectory() as folder:
        valid = Path(folder) / "valid.epub"
        damaged = Path(folder) / "damaged.epub"

        def pair(name, positive, negative, score, expected, *, local=False):
            write_epub(valid, positive)
            write_epub(damaged, negative)
            results = [score(path) for path in (valid, damaged)]
            checks.append({"name": name, "evidence": "corrected" if local else "synthetic",
                           "observed": results, "expected": expected, "passed": results == expected})

        def paragraph(identifier, text):
            return {"id": identifier, "kind": "paragraph", "text": text}

        one = paragraph("first", "Surveyors inspected the northern channel before the flood.")
        two = paragraph("second", "Engineers recorded the height of the eastern diversion gate.")
        three = paragraph("third", "Residents received the bulletin with the safety instructions.")
        note = {"id": "note", "kind": "note", "text": "Inspect the downstream valves.",
                "label": "1", "marker": "ref", "placements": ["after-paragraph", "book-end"]}
        marker = {"id": "ref", "kind": "noteref", "text": "1", "anchor": "first", "target": "note"}
        heading = {"id": "title", "kind": "heading", "text": "Field notes", "level": 1,
                   "parent": None, "toc": True}
        graph = {"id": "synthetic", "nodes": [heading, one, two, three, note, marker],
                 "order": [["first", "second"], ["first", "third"]]}
        first = f'<p>{one["text"]}<a id="ref" href="#note" role="doc-noteref">1</a></p>'
        end = f'<aside id="note" role="doc-footnote">{note["text"]} <a href="#ref" role="doc-backlink">↩</a></aside>'
        second, third = (f'<p>{row["text"]}</p>' for row in (two, three))
        start = PAGE + first
        full = start + third + second + end

        def semantics(key, axis=None):
            def score(path):
                result = semantic_score.score_epub(path, graph)[key]
                return (result[axis] if axis else result)["matched"]
            return score

        pair("relocated note and broken backlink", start + end + second + third,
             full.replace('href="#ref"', 'href="#missing"'), semantics("notes", "round_trip"), [1, 0])
        pair("book-end note and missing body", full, full.replace(end, ""),
             semantics("notes", "body_text"), [1, 0])
        pair("flexible order and true inversion", full, PAGE + second + first + third + end,
             semantics("main_order"), [2, 1])
        pair("heading demotion", full, full.replace(PAGE, '<p id="title">Field notes</p>'),
             semantics("headings", "levels"), [1, 0])

        repeated = [paragraph("first", "Return to the harbor."), paragraph("second", "Return to the harbor.")]
        refrain = "<p>Return to the harbor.</p>"
        pair("genuine repeats and extra copy", refrain * 2, refrain * 3,
             lambda path: content_counts(path, repeated), [[2, 0, 0], [2, 0, 1]])
        pair("genuine repeats and omitted copy", refrain * 2, refrain,
             lambda path: content_counts(path, repeated), [[2, 0, 0], [1, 1, 0]])
        bilingual = [paragraph("fr", "Le café est fermé."), paragraph("ar", "كِتاب")]
        positive = '<p lang="fr">Le café est fermé.</p><p lang="ar" dir="rtl">كِتاب</p>'
        pair("bilingual normalization and accent loss", positive, positive.replace("café", "cafe"),
             lambda path: content_counts(path, bilingual), [[2, 0, 0], [1, 1, 0]])

        figure = '<figure id="f"><img src="gate.svg" alt="Gate bars"/><figcaption>Gate detail.</figcaption></figure>'
        figref = {"sections": [], "tables": [], "figures": [
            {"id": "f", "node": 1, "tag": "fig", "label": "", "caption": "Gate detail."}]}

        def structure_outcome(path, evidence, check):
            return [row["status"] for row in evaluate(path, evidence)["details"] if row["check"] == check]

        pair("figure and caption association", figure + "<p>Gate overview.</p>",
             figure.replace("Gate detail.", "Gate overview.") + "<p>Gate detail.</p>",
             lambda path: structure_outcome(path, figref, "figure_caption"), [["pass"], ["fail"]])
        other = figure.replace('id="f"', 'id="other"').replace("Gate detail.", "Gate overview.")
        source = paragraph("call", "The maintenance report includes Figure 1 for reference.")
        call_graph = {"nodes": [source, {"id": "f", "kind": "figure", "text": "Gate detail."},
                                {"id": "other", "kind": "figure", "text": "Gate overview."}]}
        relation = {"kind": "figure-callout", "source": "call", "target": "f", "label": "Figure 1"}
        call = '<p>The maintenance report includes <a href="#f">Figure 1</a> for reference.</p>'

        def callout_scores(path):
            axes = layer_objects.score_callouts(path, call_graph, [relation])["dimensions"]
            return [axes[key]["pass"] for key in layer_objects.CALL_AXES]

        pair("intact callout to the wrong figure", call + figure + other,
             call.replace('href="#f"', 'href="#other"') + figure + other,
             callout_scores, [[1, 1, 1], [1, 1, 0]])
        table = '<table id="t"><tr><td>31</td><td>42</td></tr></table>'
        tabref = {"sections": [], "figures": [], "tables": [
            {"id": "t", "node": 1, "tag": "table", "wrapper": None, "rows": [
                {"group": "tbody", "cells": [{"text": value, "tag": "td", "rowspan": "1",
                                             "colspan": "1", "scope": None, "headers": []}
                                            for value in ("31", "42")]}]}]}
        pair("table cell order", table, table.replace("31</td><td>42", "42</td><td>31"),
             lambda path: structure_outcome(path, tabref, "table_cell"), [["pass", "pass"], ["fail", "fail"]])

        formula = MATH.format("<msub><mi>x</mi><mn>2</mn></msub><mo>−</mo><mn>1</mn>")
        prefix, suffix = "The experiment record shows ", " while comparison x₂−1 occurs in a quote."
        literal = "x₂−1"
        source = paragraph("formula-anchor", prefix + literal + suffix)
        equation = {"id": "formula", "kind": "inline-math", "anchor": source["id"], "text": literal,
                    "offset": len(prefix), "end": len(prefix) + len(literal), "mathml": formula}
        formgraph = {"nodes": [source, equation]}
        styled = "<i>x</i><sub>2</sub>−1"
        good = f"<p>{prefix}{styled}{suffix}</p>"
        native = f"<p>{prefix}{formula}{suffix}</p>"

        def axes(path, graph=formgraph, key="formula"):
            result = score_placements(path, graph)[key]
            return [result[name] for name in ("placement", "coverage", "structure")]

        pair("equivalent math and operator loss", good, good.replace("−1", "1", 1),
             axes, [[True, True, True], [True, False, False]])
        pair("native math and shifted index", native, native.replace("msub", "msup"),
             axes, [[True, True, True], [True, True, False]])
        pair("correct offset and identical formula elsewhere", native, native.replace(formula, ""),
             axes, [[True, True, True], [False, False, False]])

        pair("inline markup and word wrap", good.replace("experiment", "ex<em>peri</em><br/>ment"),
             good.replace('shows <i>x</i>', 'shows <i>y</i>'), axes,
             [[True, True, True], [True, False, False]])

        jats = Path(folder) / "source.xml"
        jats.write_text(f"<article><body><p>{prefix}<inline-formula>{formula}</inline-formula>"
                        f"{suffix}</p></body></article>")

        def jats_axes(path):
            result = compare(jats, path, path, objective=True)["formulas"][0]["candidate"]["axes"]
            return [result[key] for key in ("coverage", "structure", "selectable_text")]

        pair("JATS math semantics and operator loss", good, good.replace("−1", "1", 1),
             jats_axes, [[True, True, True], [None, None, False]])

        if objective_math:
            objective_math_controls(pair)
        if root is not None:
            corrected_controls(root, pair)
    return {"version": 1, "passed": all(row["passed"] for row in checks), "checks": checks}



def objective_math_controls(pair):
    prefix, suffix = "The evaluated expression is ", " in the experiment."
    all_pass = [True, True, True]
    bad_coverage = [True, False, False]
    bad_structure = [True, True, False]

    def control(name, formula, positive, negative, expected_negative):
        literal = "equation"
        anchor = {"id": "anchor", "kind": "paragraph", "text": prefix + literal + suffix}
        equation = {"id": "equation", "kind": "inline-math", "anchor": anchor["id"],
                    "text": literal, "offset": len(prefix), "end": len(prefix + literal),
                    "mathml": MATH.format(formula)}
        graph = {"nodes": [anchor, equation]}

        def score(path):
            axes = score_placements(path, graph, objective=True)["equation"]
            return [axes[axis] for axis in ("placement", "coverage", "structure")]

        pair(name, f"<p>{prefix}{positive}{suffix}</p>", f"<p>{prefix}{negative}{suffix}</p>",
             score, [all_pass, expected_negative])

    power = "<msup><mrow><mn>1</mn><mn>0</mn></mrow><mrow><mo>−</mo><mn>7</mn></mrow></msup>"
    control("scientific notation dash and operator substitution", power,
            "10<sup>–7</sup>", "10<sup>+7</sup>", bad_coverage)
    control("Unicode superscript and displaced exponent", power,
            "10⁻⁷", "10−7", bad_structure)
    control("native multi-token exponent base and shifted base", power,
            MATH.format("<msup><mn>10</mn><mn>−7</mn></msup>"),
            MATH.format("<mn>1</mn><msup><mn>0</mn><mn>−7</mn></msup>"), bad_structure)
    control("superscript and displaced subscript", "<msup><mi>x</mi><mn>2</mn></msup>",
            "x<sup>2</sup>", "x<sub>2</sub>", bad_structure)
    control("function call as subscript base",
            "<msub><mrow><mi>f</mi><mo>(</mo><mi>t</mi><mo>)</mo></mrow><mi>j</mi></msub>",
            "f(t)<sub>j</sub>", "f(t<sub>j</sub>)", bad_coverage)
    control("symbolic function and displaced subscript",
            "<msub><mrow><mo>∅</mo><mo>(</mo><mi>w</mi><mo>)</mo></mrow><mi>j</mi></msub>",
            "∅(w)<sub>j</sub>", "∅(w<sub>j</sub>)", bad_coverage)
    fraction = "<mfrac><mi>x</mi><mrow><mi>y</mi><mo>+</mo><mi>z</mi></mrow></mfrac>"
    control("linear fraction and missing denominator grouping", fraction,
            "x⁄(y+z)", "x/y+z", bad_structure)
    control("native fraction and wrong denominator grouping", fraction, MATH.format(fraction),
            MATH.format("<mfrac><mi>x</mi><mi>y</mi></mfrac><mo>+</mo><mi>z</mi>"), bad_structure)
    control("math alphabet and wrong identifier variant", '<mi mathvariant="script">B</mi>',
            "ℬ", "B", bad_coverage)
    control("en dash range and substituted arithmetic minus", "<mtext>1–3</mtext>",
            "1–3", "1−3", bad_coverage)

    before = "A separate preliminary note introduces the result of the experiment, "
    after = ", which establishes a reproducible baseline for later tests."
    anchor = {"id": "prose", "kind": "paragraph", "text": before + "z" + after}
    equation = {"id": "cross-block", "kind": "inline-math", "anchor": anchor["id"],
                "text": "z", "offset": len(before), "end": len(before + "z"),
                "mathml": MATH.format("<mi>z</mi>")}
    graph = {"nodes": [anchor, equation]}

    def cross_block_score(path):
        axes = score_placements(path, graph, objective=True)["cross-block"]
        return [axes[axis] for axis in ("placement", "coverage", "structure")]

    first = "<p>The result was reported as part of the experiment.</p>"
    left = "<p>introduces the result of the experiment, </p>"
    right = "<p>, which establishes a reproducible baseline for later tests.</p>"
    corrected = first + left + "<p>z" + right[3:]
    missing = first + left + right
    pair("paired prose across paragraphs and a missing equation", corrected, missing,
         cross_block_score, [all_pass, [False, False, False]])
    pair("paired prose and duplicated candidate windows", corrected, corrected + corrected,
         cross_block_score, [all_pass, [None, None, None]])
    pair("paired prose and intervening object", corrected, first + left + "<figure/>" + right,
         cross_block_score, [all_pass, [None, None, None]])


def corrected_controls(root, pair):
    subjects = ("civic-qld-banana", "civic-wmde-cc-guide", "hal-licenses-slides-fr",
                "plos-one-0337884", "sbc-0087-ar-en")
    for doc in subjects:
        graph = json.loads((root / "effective" / f"{doc}.json").read_text())
        excluded = {row.get("anchor") for row in graph["nodes"] if row["kind"] == "inline-math"}
        prose = next(row for row in graph["nodes"] if row["kind"] == "paragraph" and row["id"] not in excluded)
        pair(f"{doc} corrected prose coverage", f'<p>{escape(prose["text"])}</p>', "",
             lambda path: content_counts(path, [prose]), [[1, 0, 0], [0, 1, 0]], local=True)
        if doc == "plos-one-0337884":
            corrected_math_controls(graph, pair)
        elif doc == "civic-wmde-cc-guide":
            corrected_note_controls(graph, pair)
        elif doc == "sbc-0087-ar-en":
            corrected_bilingual_controls(graph, pair)


def render_intervals(text, rows, *, omit=None):
    runs, cursor = [], 0
    for equation in sorted(rows, key=interval):
        start, end = interval(equation)
        runs.append(escape(text[cursor:start]))
        if equation["id"] != omit:
            runs.append(equation["mathml"])
        cursor = end
    runs.append(escape(text[cursor:]))
    return "".join(runs)


def corrected_math_controls(graph, pair):
    nodes = {row["id"]: row for row in graph["nodes"]}
    equations = [row for row in nodes.values() if row["kind"] == "inline-math"]
    single = nodes["pone.0337884.e010"]
    old_offset = single["element_review"]["original_fields"]["offset"]
    if old_offset == single["offset"]:
        raise ValueError("Control requires an independently corrected offset")
    anchor = nodes[single["anchor"]]
    in_prose = [row for row in equations if row["anchor"] == anchor["id"]]
    positive = "<p>" + render_intervals(anchor["text"], in_prose) + "</p>"
    negative = "<p>" + render_intervals(anchor["text"], in_prose, omit=single["id"]) + "</p>"

    def score_one(path, selected):
        result = score_placements(path, graph)[selected]
        return [result[key] for key in ("placement", "coverage", "structure")]

    pair("corrected PLOS single glyph at prose offset", positive, negative,
         lambda path: score_one(path, single["id"]),
         [[True, True, True], [False, False, False]], local=True)

    old = dict(single, offset=old_offset, end=old_offset + single["end"] - single["offset"])
    stale = {"nodes": [old if node["id"] == single["id"] else node for node in graph["nodes"]]}

    def compare_offsets(path):
        expected = score_placements(path, graph)[single["id"]]["structure"]
        stale_score = score_placements(path, stale)[single["id"]]["structure"]
        return [expected, stale_score]

    pair("corrected PLOS offset against legacy offset", positive, negative, compare_offsets,
         [[True, None], [False, None]], local=True)

    repeated = nodes["pone.0337884.e075"]
    table = nodes[repeated["anchor"]]
    in_cells = defaultdict(list)
    for row in equations:
        if row["anchor"] == table["id"] and row.get("cell"):
            cell = row["cell"]
            in_cells[cell["row"], cell["col"]].append(row)

    def render_table(omit=None, alternate=False, swap=False, anchors_only=False):
        identifier = "new-table-id" if alternate else table["id"]
        rows = [f'<table id="{escape(identifier)}">']
        for r, cells in enumerate(table["rows"]):
            rows.append("<tr>")
            for c, cell in enumerate(cells):
                tag = "td" if cell["role"] == "cell" else "th"
                row = ({1: 2, 2: 1}.get(r, r) if swap and c == 0 else r)
                text = render_intervals(table["rows"][row][c]["text"], in_cells[row, c], omit=omit)
                rows.append(f"<{tag}>{text}</{tag}>")
            rows.append("</tr>")
        html = "".join([*rows, "</table>"])
        if alternate and not anchors_only:
            caption = nodes[table["captions"][0]]["text"]
            return f"<figure><figcaption>{escape(caption)}</figcaption>{html}</figure>"
        return html

    pair("corrected PLOS repeated glyphs at exact table cell", render_table(alternate=True),
         render_table(repeated["id"], alternate=True),
         lambda path: score_one(path, repeated["id"]),
         [[True, True, True], [False, False, False]], local=True)

    table_with_caption = render_table(alternate=True)
    pair("corrected PLOS math in swapped cells", table_with_caption, render_table(alternate=True, swap=True),
         lambda path: score_one(path, "pone.0337884.e071"),
         [[True, True, True], [True, False, False]], local=True)
    unlabelled = render_table(alternate=True, anchors_only=True)
    pair("corrected PLOS unlabelled distinct table and ambiguous duplicates", unlabelled,
         unlabelled + unlabelled.replace('id="new-table-id"', 'id="other-table-id"'),
         lambda path: score_one(path, repeated["id"]),
         [[True, True, True], [None, None, None]], local=True)



def corrected_note_controls(graph, pair):
    nodes = {row["id"]: row for row in graph["nodes"]}
    marker = nodes["noteref-1"]
    note = nodes[marker["target"]]
    anchor = nodes[marker["anchor"]]
    text, offset = anchor["text"], marker["offset"]
    reference = '<a id="ref" role="doc-noteref" href="#note">' + escape(marker["text"]) + "</a>"
    paragraph = "<p>" + escape(text[:offset]) + reference + escape(text[offset:]) + "</p>"
    after = "<p>The catalog remains available for readers to consult.</p>"
    body = '<aside id="note" role="doc-footnote">' + escape(note["text"]) + (
        ' <a href="#ref" role="doc-backlink">↩</a></aside>')
    shortened = body.replace(escape(note["text"]), escape(note["text"].rsplit(" ", 7)[0]))

    def score(path):
        notes = semantic_score.score_epub(path, graph)["notes"]
        return [notes[metric]["matched"] for metric in ("body_text", "round_trip", "placement")]

    pair("corrected German relocated full note and lost clause", paragraph + after + body,
         paragraph + after + shortened, score, [[1, 1, 1], [0, 0, 0]], local=True)


def corrected_bilingual_controls(graph, pair):
    nodes = {row["id"]: row for row in graph["nodes"]}
    arabic, english = (nodes[key] for key in ("p002-r002", "p002-r004"))
    text = arabic["text"]
    mark = next(i for i, char in enumerate(text) if unicodedata.category(char) == "Mn")
    tail = f'<p lang="en">{escape(english["text"])}</p>'
    good = f'<p lang="ar" dir="rtl">{escape(text)}</p>' + tail
    bad = f'<p lang="ar" dir="rtl">{escape(text[:mark] + text[mark + 1:])}</p>' + tail
    pair("corrected bilingual vowel loss", good, bad,
         lambda path: content_counts(path, [arabic, english]), [[2, 0, 0], [1, 1, 0]], local=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--objective-math", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    result = run_controls(args.root, objective_math=args.objective_math)
    report = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(report)
    else:
        print(report, end="")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
