"""Order-sensitive Unicode edit counts and independent multiset diagnostics.

literal_* uses every code point, including whitespace. Other counts refer
to the source and reading text after collapsing runs of
whitespace (including line and page breaks) to one ASCII space and stripping
outer whitespace. No case, punctuation, script or compatibility folding.
Only reflow_* tolerates canonical composition and discretionary hyphenation.
"""

from collections import Counter
import re
import unicodedata as ud

from rapidfuzz.distance import Levenshtein

# Native edit scripts cost roughly the product of the input lengths in bit
# operations. Cap the product for a single alignment and use smaller leaves
# when subdividing long documents. Small documents always get an exact CER.
_LIMIT = 48_000
_EXACT_LIMIT = 256_000
_LEAF = 8_192
_ANCHOR = 32
_GRAM = 5
_BREAK = re.compile(r"(?<=\w)[\u00ad\u2010-][ \t]*\r?\n[ \t]*(?=\w)")
_WORD = re.compile(r"\w+")
_OP_KEYS = {"insert": "insertions", "delete": "deletions", "replace": "substitutions"}
_FIELDS = ("digits", "math", "punctuation", "marks", "letters", "rtl", "cjk",
           "scripts", "symbols")


def _reflow(text):
    # A hard hyphen at line end may be intentional. Keep the strict score
    # alongside this heuristic. Normalization applies equally to both texts.
    joined = _BREAK.sub("", text).replace("\u00ad", "")
    return ud.normalize("NFC", " ".join(joined.split()))


def _cut(a, b):
    """Look for a unique shared phrase near the midpoint, else bisect."""
    for j in (4, 3, 5, 2, 6):
        i = len(a) * j // 8
        fragment = a[i:i + _ANCHOR]
        k = b.find(fragment)
        if (len(b) // 8 < k < len(b) * 7 // 8 and
                a.find(fragment) == i == a.rfind(fragment) and b.rfind(fragment) == k):
            return i, k
    return len(a) // 2, len(b) // 2


def _sample(a, b, tag, p, q):
    return {
        "op": tag,
        "ref_offset": p,
        "out_offset": q,
        "ref_codepoint": None if tag == "insert" else f"U+{ord(a[p]):04X}",
        "out_codepoint": None if tag == "delete" else f"U+{ord(b[q]):04X}",
    }


def _align(a, b, counts, exact, damage=None, samples=None, limit=10):
    """Return (cost, bounded). Each cut fixes a monotone alignment boundary.

    Concatenating the leaf edit scripts gives a valid transformation, hence
    a lower bound of abs(length delta) and an upper bound of returned cost
    on the true edit distance. Segment-level counts share that alignment.
    """
    if a == b:
        return 0, 0
    if min(len(a), len(b)) == 0:
        if damage is not None:
            damage[0].update(a)
            damage[1].update(b)
            if samples is not None:
                for idx in range(min(limit - len(samples), len(a) + len(b))):
                    samples.append(_sample(a, b, "delete" if a else "insert",
                                           idx if a else 0, idx if b else 0))
            counts["deletions"] += len(a)
            counts["insertions"] += len(b)
            counts["missing_spaces"] += a.count(" ")
            counts["extra_spaces"] += b.count(" ")
        return len(a) + len(b), 0
    if Levenshtein.editops.__module__.endswith("_py"):
        raise RuntimeError("Native RapidFuzz required. Install its wheel on an executable filesystem.")
    if exact and len(a) * len(b) > _EXACT_LIMIT ** 2:
        raise ValueError("Exact comparison exceeds the 256000² character product limit")
    bounded = int(not exact and len(a) * len(b) > _LIMIT ** 2)
    total = 0
    todo = [(0, len(a), 0, len(b))]
    while todo:
        i, j, k, m = todo.pop()
        x, y = a[i:j], b[k:m]
        if x == y:
            continue
        if bounded and len(x) * len(y) > _LEAF ** 2 and min(len(x), len(y)) >= _ANCHOR * 8:
            u, v = _cut(x, y)
            todo.extend(((i + u, j, k + v, m), (i, i + u, k, k + v)))
            continue
        if damage is None:
            total += Levenshtein.distance(x, y)
            continue
        lost, added = damage
        ops = Levenshtein.editops(x, y)
        total += len(ops)
        for tag, p, q in ops:
            if samples is not None and len(samples) < limit:
                samples.append(_sample(a, b, tag, i + p, k + q))
            counts[_OP_KEYS[tag]] += 1
            if tag != "insert":
                lost[x[p]] += 1
            if tag != "delete":
                added[y[q]] += 1
            if tag != "insert" and x[p] == " ":
                counts["missing_spaces"] += 1
                if tag == "delete" and _joined(a, i + p, b, k + q):
                    counts["joins"] += 1
            if tag != "delete" and y[q] == " ":
                counts["extra_spaces"] += 1
                if tag == "insert" and _joined(b, k + q, a, i + p):
                    counts["splits"] += 1
    return total, bounded


def _joined(spaced, p, solid, q):
    """Only count fusion of otherwise intact adjacent alphanumeric edges."""
    return (0 < p < len(spaced) - 1 and 0 < q < len(solid)
            and solid[q - 1:q + 1].isalnum()
            and spaced[p - 1] == solid[q - 1] and spaced[p + 1] == solid[q])


def _inventory(out, name, left, right):
    out["ref_" + name] = left.total()
    out["out_" + name] = right.total()
    out["matched_" + name] = sum(min(n, right[c]) for c, n in left.items())


def _classes(ch):
    cat = ud.category(ch)
    if cat == "Nd":
        yield "digits"
    if cat == "Sm":
        yield "math"
    if cat.startswith("P"):
        yield "punctuation"
    if cat.startswith("S"):
        yield "symbols"
    if cat.startswith("L"):
        yield "letters"
    if ud.bidirectional(ch) in ("R", "AL", "AN"):
        yield "rtl"
    if ud.name(ch, "").startswith(("CJK ", "HANGUL ", "KATAKANA ", "HIRAGANA ")):
        yield "cjk"
    if ud.decomposition(ch).startswith(("<super>", "<sub>")):
        yield "scripts"


def _groups(chars):
    groups = {key: Counter() for key in _FIELDS}
    for c, n in chars.items():
        for key in _classes(c):
            groups[key][c] += n
        for mark in ud.normalize("NFD", c):
            if ud.category(mark).startswith("M"):
                groups["marks"][mark] += n
    return groups


def _grams(s):
    return Counter(s[i:i + _GRAM] for i in range(len(s) - _GRAM + 1))


def score(reference: str, actual: str, *, exact: bool = False,
          samples: list | None = None, limit: int = 10) -> dict[str, int]:
    """Return additive counts. Divide edits by ref_chars only for nonempty references.

    Missing/extra characters are multiset deficits/excesses, including spaces.
    A substitution thus contributes one to each. No particular cause (e.g.
    duplication or transposition) is implied. Words are Unicode regex word
    runs. Overlapping five-code-point grams capture local order even for
    writing systems without word separators. Categories can overlap.
    """
    a, b = " ".join(reference.split()), " ".join(actual.split())
    out = dict.fromkeys(("insertions", "deletions", "substitutions", "missing_spaces",
                         "extra_spaces", "joins", "splits"), 0)
    lost, added = Counter(), Counter()
    out["edits"], out["bounded"] = _align(a, b, out, exact, (lost, added), samples, limit)
    out["literal_ref_chars"], out["literal_out_chars"] = len(reference), len(actual)
    if reference == a and actual == b:
        out["literal_edits"], out["literal_bounded"] = out["edits"], out["bounded"]
    else:
        out["literal_edits"], out["literal_bounded"] = _align(reference, actual, out, exact)
    ra, rb = _reflow(reference), _reflow(actual)
    out["reflow_ref_chars"], out["reflow_out_chars"] = len(ra), len(rb)
    if ra == a and rb == b:
        out["reflow_edits"], out["reflow_bounded"] = out["edits"], out["bounded"]
    else:
        out["reflow_edits"], out["reflow_bounded"] = _align(ra, rb, out, exact)
    left, right = Counter(a), Counter(b)
    _inventory(out, "chars", left, right)
    out["missing_chars"] = len(a) - out["matched_chars"]
    out["extra_chars"] = len(b) - out["matched_chars"]
    lgroup, rgroup = _groups(left), _groups(right)
    lost_groups, added_groups = _groups(lost), _groups(added)
    out["lost_chars"] = lost.total()
    out["added_chars"] = added.total()
    out["aligned_chars"] = len(a) - out["lost_chars"]
    for key in _FIELDS:
        _inventory(out, key, lgroup[key], rgroup[key])
        out["lost_" + key] = lost_groups[key].total()
        out["added_" + key] = added_groups[key].total()
        out["aligned_" + key] = out["ref_" + key] - out["lost_" + key]
    _inventory(out, "words", Counter(_WORD.findall(a)), Counter(_WORD.findall(b)))
    _inventory(out, "grams", _grams(a), _grams(b))
    return out
