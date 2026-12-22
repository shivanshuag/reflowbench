from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from reflowbench.dense_math import assess_dense_math
from reflowbench.reflow_controls import MATH, score_placements, write_epub


LEFT = "The measured signal at this point uses "
RIGHT = " throughout the remaining observation period."


def assessment(tmp_path, formulas, separators, bodies, baseline=None):
    text, equations = LEFT, []
    for formula, separator in zip(formulas, [*separators, ""], strict=True):
        start = len(text)
        text += formula
        equations.append({
            "id": formula,
            "anchor": "source",
            "kind": "inline-math",
            "offset": start,
            "end": len(text),
            "text": formula,
            "mathml": MATH.format(f"<mi>{formula}</mi>"),
        })
        text += separator
    nodes = [{"id": "source", "kind": "paragraph", "text": text + RIGHT}, *equations]
    path = tmp_path / "test.epub"
    write_epub(path, "".join(bodies))
    if baseline is None:
        baseline = {formula: dict.fromkeys(("placement", "coverage", "structure")) for formula in formulas}
    return assess_dense_math(path, {"nodes": nodes}, baseline)


class DenseMathTest(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)

    def test_oversized_duplicate_context_blocks_individual_credit(self):
        good = f"<p>{LEFT}a, then b{RIGHT}</p>"
        duplicate = f"<p>{LEFT}<img src='unavailable.svg' />{'z' * 200}, then b{RIGHT}</p>"
        report = assessment(self.directory, ["a", "b"], [", then "], [good, duplicate])
        self.assertEqual(report, {"slots": {}, "groups": []})

    def test_native_math_boundaries_can_split_whitespace_only_group(self):
        native = "".join(MATH.format(f"<mi>{glyph}</mi>") for glyph in "ab")
        report = assessment(self.directory, ["a", "b"], [" "], [f"<p>{LEFT}{native}{RIGHT}</p>"])
        self.assertEqual(report["slots"], {
            key: dict.fromkeys(("placement", "coverage", "structure"), True) for key in ("a", "b")
        })
        self.assertEqual(report["groups"][0]["status"], "unique_split")

    def test_independent_slot_remains_resolvable_in_ambiguous_group(self):
        report = assessment(self.directory, ["a", "b", "c"], [", then ", " "],
                            [f"<p>{LEFT}a, then b c{RIGHT}</p>"])
        self.assertEqual(report["slots"], {"a": {"placement": True, "coverage": True, "structure": True}})
        self.assertEqual(report["groups"][0]["status"], "ambiguous_split")
        self.assertEqual(report["groups"][0]["resolved_slot_ids"], ["a"])

    def test_any_prior_joint_failure_is_preserved(self):
        baseline = {
            "a": {"placement": True, "coverage": False, "structure": None},
            "b": {"placement": None, "coverage": None, "structure": None},
        }
        report = assessment(self.directory, ["a", "b"], [", then "],
                            [f"<p>{LEFT}a, then b{RIGHT}</p>"], baseline)
        self.assertEqual(report["slots"], {"b": {"placement": True, "coverage": True, "structure": True}})
        self.assertEqual(baseline["a"], {"placement": True, "coverage": False, "structure": None})

    def test_prose_language_and_renamed_identifiers_do_not_affect_verdicts(self):
        def score(path, ids, left, separator, right):
            anchor, first, second = ids
            starts = (len(left), len(left + "a" + separator))
            graph = {"nodes": [
                {"id": anchor, "kind": "paragraph", "text": left + "a" + separator + "b" + right},
                *({"id": slot, "kind": "inline-math", "anchor": anchor, "text": glyph,
                   "offset": start, "end": start + 1, "mathml": MATH.format(f"<mi>{glyph}</mi>")}
                  for slot, glyph, start in zip((first, second), "ab", starts, strict=True)),
            ]}
            baseline = score_placements(path, graph, objective=True, exact_prose_windows=True,
                                        text_prose_windows=True)
            additions = assess_dense_math(path, graph, baseline)["slots"]
            return [baseline[slot] for slot in (first, second)], [additions.get(slot) for slot in (first, second)]

        contexts = {
            "en": (LEFT, ", then ", RIGHT),
            "el": ("Η ομάδα μέτρησης στο εργαστήριο χρησιμοποίησε ", ", και μετά ",
                   " κατά την επόμενη περίοδο παρατήρησης."),
            "ar": ("استخدم فريق القياس في المختبر ", "، ثم ", " خلال فترة المراقبة التالية."),
        }
        passed = dict.fromkeys(("placement", "coverage", "structure"), True)
        failed = {**passed, "coverage": False, "structure": False}
        unknown = dict.fromkeys(passed)
        for lang, (left, separator, right) in contexts.items():
            attrs = f'lang="{lang}"' + (' dir="rtl"' if lang == "ar" else "")
            for split in (False, True):
                for observed, verdict in (("b", passed), ("c", failed)):
                    with self.subTest(lang=lang, split=split, observed=observed):
                        original = self.directory / "original.epub"
                        renamed = self.directory / "renamed.epub"
                        boundary = (f'{separator.rstrip()}</p><p id="second" {attrs}>'
                                    if split else separator)
                        write_epub(original, f'<p id="first" {attrs}>{left}a{boundary}{observed}{right}</p>')
                        with ZipFile(original) as source, ZipFile(renamed, "w") as target:
                            for name in source.namelist():
                                data = source.read(name)
                                if name in {"book.opf", "nav.xhtml"}:
                                    data = data.replace(b"content.xhtml", b"alternate.xhtml")
                                if name == "content.xhtml":
                                    name = "alternate.xhtml"
                                    data = data.replace(b'id="first"', b'id="entry-8"').replace(
                                        b'id="second"', b'id="entry-12"')
                                target.writestr(name, data)
                        before = score(original, ("p", "a", "b"), left, separator, right)
                        after = score(renamed, ("reference-8", "item-17", "item-29"), left, separator, right)
                        expected = [passed, verdict]
                        self.assertEqual(before, after)
                        self.assertEqual(after, ([unknown] * 2, expected) if split else (expected, [None] * 2))
