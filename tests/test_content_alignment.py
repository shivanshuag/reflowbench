import unittest

from reflowbench.content_alignment import align


def units(*phrases):
    return [{"id": str(i), "text": phrase} for i, phrase in enumerate(phrases)]


class ContentAlignmentTests(unittest.TestCase):
    def test_moved_paragraph_and_word_and_merged_boundaries(self):
        paragraph = ("Researchers measured the number of birds along the eastern coast. " * 7)[:439]
        text = f"{paragraph} An ordinary second paragraph. Appendix"
        result = align(units("Appendix", "An ordinary second paragraph.", paragraph), text)
        assert result["unresolved"] == []
        assert result["extras"] == []
        assert [match["start"] for match in result["matches"]] == [470, 440, 0]
        assert {match["method"] for match in result["matches"]} == {"exact"}


    def test_punctuation_and_inserted_and_missing_words(self):
        phrase = "The swift brown fox jumped over a fallen tree."
        for actual, edits in [
            ("The swift brown fox carefully jumped over a fallen tree.", 10),
            ("The swift brown fox jumped over a tree.", 7),
            ("The swift brown fox jumped over a fallen tree!", 1),
        ]:
            text = f"Introduction {actual} Postscript"
            result = align(units(phrase, "Missing section"), text)
            assert result["matches"] == [
                {"id": "0", "start": 13, "end": 13 + len(actual), "method": "fuzzy", "edits": edits}
            ]
            assert result["unresolved"] == ["1"]
            assert [text[a:b] for a, b in result["extras"]] == ["Introduction", "Postscript"]


    def test_duplicate_occurrences_use_distinct_spans_and_ambiguous_counts_stay_unresolved(self):
        phrase = "The common opening sentence."
        result = align(units(phrase, phrase), f"{phrase} {phrase}")
        assert [match["start"] for match in result["matches"]] == [0, len(phrase) + 1]
        assert align(units(phrase, phrase), phrase)["unresolved"] == ["0", "1"]
        text = f"{phrase} The common opening sentence! {phrase}"
        result = align(units(phrase), text)
        assert result == {"matches": [], "unresolved": ["0"], "extras": [[0, len(text)]]}


    def test_two_equally_plausible_fuzzy_hits_stay_unresolved(self):
        text = "The swift brown fox jumped over a fallen tree! The swift brown fox jumped over a fallen tree?"
        result = align(units("The swift brown fox jumped over a fallen tree."), text)
        assert result == {"matches": [], "unresolved": ["0"], "extras": [[0, len(text)]]}


    def test_shared_phrase_and_subword_do_not_claim_output(self):
        text = "Catalog The committee met yesterday for a public hearing."
        result = align(units("Cat", "The committee met yesterday to revise the entire proposal."), text)
        assert result == {"matches": [], "unresolved": ["0", "1"], "extras": [[0, len(text)]]}

    def test_fuzzy_span_better_matching_repeated_unit_stays_unresolved(self):
        repeated = "The committee approved 19 proposals in the morning."
        variant = "The committee approved 27 proposals in the morning."
        changed = "The committee approved 19 proposals in the morning!"
        result = align(units(repeated, variant, repeated), f"{repeated} {changed}")
        self.assertEqual(result["unresolved"], ["0", "1", "2"])

    def test_repeated_numeric_template_requires_its_own_evidence(self):
        first = "Purchase price: $196,018 Annual return: $52 per unit Payback period: 6 years"
        second = "Purchase price: $79,690 Annual return: $62 per unit Payback period: 7 years"
        interleaved = "Purchase price: Annual return: $196,018 $ per unit 52 Payback period: 6 years"
        result = align(units(first, second), interleaved)
        self.assertEqual(result["unresolved"], ["0", "1"])

    def test_ordinary_number_change_remains_measurable(self):
        phrase = "Purchase price: $79,690 Annual return: $62 per unit Payback period: 7 years"
        actual = phrase.replace("79,690", "79,691")
        result = align(units(phrase), actual)
        self.assertEqual([match["edits"] for match in result["matches"]], [1])

    def test_unsegmented_lines_match_inside_reflowed_blocks_in_output_order(self):
        first = "川の水位を 毎朝確認する"
        second = "新しい測定器を取り付けた"
        actual_first = "川の水位を毎朝確認する"
        actual_second = "新しい測定器を 取り付けた"
        text = actual_second + actual_first
        result = align(units(first, second), text)
        self.assertEqual(result["unresolved"], [])
        self.assertEqual(result["extras"], [])
        self.assertEqual(
            [(m["start"], m["end"], m["edits"]) for m in result["matches"]],
            [(len(actual_second), len(text), 1), (0, len(actual_second), 1)],
        )

    def test_multilingual_spacing_edits_retain_original_offsets(self):
        for phrase, output in (
            ("أسلوب جديد للدراسة", "أسلوبجد يد للدراسة"),
            ("Eine gründliche Prüfung", "Einegründliche Prüf ung"),
        ):
            text = f"Opening {output} Closing"
            result = align(units(phrase), text)
            self.assertEqual(result["matches"], [
                {"id": "0", "start": 8, "end": 8 + len(output), "method": "whitespace",
                 "edits": 2},
            ])

    def test_whitespace_equivalent_surplus_is_ambiguous(self):
        phrase = "研究成果を来年度公開する"
        variant = "研究成果を来年度 公開する"
        self.assertEqual(align(units(phrase), f"{phrase} {variant}")["unresolved"], ["0"])
        self.assertEqual(align(units(phrase, variant), f"{phrase} {variant}")["unresolved"], ["0", "1"])
        result = align(units(phrase, phrase), f"{phrase} {variant}")
        self.assertEqual([match["edits"] for match in result["matches"]], [0, 1])

    def test_damaged_unsegmented_passages_and_short_embedded_labels_stay_unresolved(self):
        phrase = "研究成果を来年度公開する"
        for damaged in ("研究成果を今年度公開する", "来年度公開する研究成果を", "研究成果を 目次 来年度公開する"):
            self.assertEqual(align(units(phrase), damaged)["unresolved"], ["0"])
        self.assertEqual(align(units("研究成果"), phrase)["unresolved"], ["0"])
        self.assertEqual(align(units("committee"), "subcommittee")["unresolved"], ["0"])
