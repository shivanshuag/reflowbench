# Adapted for ReflowBench from Vermicell EPUB converters (see NOTICE).
"""Closed-form examples independent of the extraction pipeline."""

import random
import unittest

from rapidfuzz.distance import Levenshtein

from reflowbench.metrics import score


class FidelityTests(unittest.TestCase):
    def test_literals_and_reflow(self):
        self.assertEqual(score(" a  b\nc ", "a b c")["literal_edits"], 4)
        self.assertEqual(score(" a  b\nc ", "a b c")["edits"], 0)
        row = score("co-\noperate e\u0301\u00ad", "cooperate é")
        self.assertGreater(row["edits"], 0)
        self.assertEqual(row["reflow_edits"], 0)
        self.assertEqual(row["matched_marks"], 1)
        for a, b in (("co-op", "coop"), ("½", "1/2"), ("Z", "z"), ("ﬀ", "ff")):
            self.assertGreater(score(a, b)["reflow_edits"], 0)

    def test_unicode_counting_and_categories(self):
        row = score("x² − y₃ = ٥. 世界!", "x² + y₄ = ٥. 世!")
        self.assertEqual((row["ref_digits"], row["matched_digits"]), (1, 1))
        self.assertEqual((row["ref_math"], row["matched_math"]), (2, 1))
        self.assertEqual((row["ref_scripts"], row["matched_scripts"]), (2, 1))
        self.assertEqual((row["ref_cjk"], row["matched_cjk"]), (2, 1))
        self.assertEqual((row["ref_punctuation"], row["matched_punctuation"]), (2, 2))
        self.assertEqual(score("😀", "🙃")["substitutions"], 1)

    def test_edit_path_classes(self):
        row = score("12", "21")
        self.assertEqual(row["matched_digits"], 2)
        self.assertLess(row["aligned_digits"], 2)
        row = score("x²+3", "x³+2")
        self.assertEqual(row["aligned_math"], 1)
        for key in ("digits", "scripts"):
            self.assertEqual(row["aligned_" + key], 0)
            self.assertEqual(row["lost_" + key], 1)
            self.assertEqual(row["added_" + key], 1)
        row = score("a\u0301+ŵ", "a\u0300−w")
        self.assertEqual(row["lost_marks"], 2)
        self.assertEqual(row["added_marks"], 1)
        self.assertEqual(row["lost_math"], 1)
        self.assertEqual(row["added_math"], 1)
        self.assertEqual(row["aligned_letters"], 1)

    def test_damage_accounting(self):
        for a, b in (("1😃", ""), ("", "a²+五"), ("ب٢", "2"),
                     ("a" * 50000 + "3", "1" + "a" * 49999 + "2")):
            row = score(a, b)
            for key in ("digits", "math", "punctuation", "marks", "letters", "rtl",
                        "cjk", "scripts", "symbols", "chars"):
                n = row["aligned_" + key]
                self.assertLessEqual(n, row["matched_" + key])
                self.assertEqual(n + row["lost_" + key], row["ref_" + key])
                self.assertEqual(n + row["added_" + key], row["out_" + key])
        self.assertEqual(row["bounded"], 1)
        self.assertEqual(row["added_digits"], 2)
        self.assertEqual(row["lost_digits"], 1)

    def test_boundary_errors(self):
        for a, b in (("a b", "ab"), ("پر سی", "پرسی"), ("1 23", "123")):
            self.assertEqual(score(a, b)["joins"], 1)
            self.assertEqual(score(b, a)["splits"], 1)
        row = score("a. b", "a.b")
        self.assertEqual((row["missing_spaces"], row["joins"]), (1, 0))
        self.assertEqual(score("one two", "")["joins"], 0)

    def test_reordered_duplicate_and_omitted(self):
        a = "مرحبا بالعالم"
        row = score(a, a[::-1])
        self.assertEqual(row["ref_rtl"], row["matched_rtl"])
        self.assertEqual(row["missing_chars"], 0)
        self.assertEqual(row["extra_chars"], 0)
        self.assertGreater(row["edits"], 0)
        self.assertLess(row["matched_grams"], row["ref_grams"])
        row = score("cat dog cat", "cat dog dog")
        self.assertEqual(row["matched_words"], 2)
        self.assertEqual((row["missing_chars"], row["extra_chars"]), (3, 3))

    def test_empty(self):
        self.assertEqual(score("", "")["edits"], 0)
        self.assertEqual(score("", "a b")["insertions"], 3)
        self.assertEqual(score("a b", "")["deletions"], 3)
        self.assertEqual(score("a b", "")["missing_spaces"], 1)

    def test_accounting(self):
        rng = random.Random(34)
        for _ in range(100):
            a, b = ("".join(rng.choices("abc １２ ب", k=rng.randrange(70))) for _ in range(2))
            row = score(a, b)
            self.assertEqual(row["literal_edits"], Levenshtein.distance(a, b))
            self.assertEqual(row["bounded"], 0)
            self.assertEqual(row["edits"], sum(row[k] for k in
                             ("substitutions", "deletions", "insertions")))
            self.assertEqual(row["ref_chars"] + row["insertions"],
                             row["out_chars"] + row["deletions"])
            self.assertEqual(len(a.split()) - len(b.split()),
                             row["missing_spaces"] - row["extra_spaces"]
                             + int(bool(a.strip())) - int(bool(b.strip())))

    def test_reflow_paragraphs(self):
        self.assertEqual(score("new-\r\n  born", "newborn")["reflow_edits"], 0)
        for gap in ("\n\n", "\n \f ", "\n \n", "\f\n"):
            self.assertGreater(score("new-" + gap + "born", "newborn")["reflow_edits"], 0)

    def test_samples(self):
        edits = []
        row = score("🐚   2", "🐚3", samples=edits, limit=1)
        self.assertEqual(row["edits"], 2)
        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0]["ref_offset"], 1)
        self.assertEqual(edits[0]["ref_codepoint"], "U+0020")
        for a, b in (("", "🐚"), ("🐚", "")):
            edits = []
            score(a, b, samples=edits)
            self.assertEqual(edits[0]["ref_codepoint"], "U+1F41A" if a else None)
            self.assertEqual(edits[0]["out_codepoint"], "U+1F41A" if b else None)
        a = "a" * 50000
        edits = []
        score(a, "b" + a[1:-1] + "c", samples=edits)
        self.assertEqual([e["ref_offset"] for e in edits], [0, 49999])
        self.assertEqual([e["out_offset"] for e in edits], [0, 49999])

    def test_exact(self):
        a = "alpha beta gamma " * 3500
        row = score(a, "δ " + a, exact=True)
        self.assertEqual(row["bounded"], 0)
        self.assertEqual(row["edits"], 2)
        with self.assertRaises(ValueError):
            score(a * 5, "β" + a * 5, exact=True)

    def test_bounded_script(self):
        a = "alpha beta gamma " * 3500
        b = "δ " + a
        row = score(a, b)
        self.assertEqual(row["bounded"], 1)
        self.assertGreaterEqual(row["edits"], 2)
        self.assertEqual(row["insertions"] - row["deletions"], 2)
        self.assertEqual(score(a, a)["edits"], 0)
