import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts.content_run import intersection, inventory, measure, run


class ContentRunTests(unittest.TestCase):
    @patch("scripts.content_run.frozen_inputs")
    @patch("scripts.content_run.read_json")
    def test_frozen_document_count_uses_legacy_pin(self, read_json, frozen_inputs):
        records = [{"id": f"doc-{index}"} for index in range(25)]
        frozen_inputs.return_value = ([(record, {}, None) for record in records], [()] * 25)
        legacy = {"freeze_sha256": "digest", "documents": records,
                  "bins": {"all": {"documents": 25}}, "tools": {}}
        pin = {"converters": {}, "document_id": "absent"}
        args = SimpleNamespace(pilot=Mock(), math_pin=Mock())
        read_json.side_effect = [legacy, pin]
        with self.assertRaisesRegex(ValueError, "Pinned math document is absent"):
            run(args)

        legacy["bins"]["all"]["documents"] = 5
        read_json.side_effect = [legacy, pin]
        with self.assertRaisesRegex(ValueError, "document count differs"):
            run(args)

    def test_edits_and_order_are_independent(self):
        first = "The source describes different seasonal approaches to sustainable farming."
        second = "Separate findings describe improvements made to inpatient recovery."
        units = [{"id": "first", "text": first}, {"id": "second", "text": second}]
        counts, details = measure(units, f"{second} {first.replace('farming', 'farmimg')}", False)
        self.assertEqual(counts["matched_units"], 2)
        self.assertEqual(counts["matched_edits"], 1)
        self.assertEqual(counts["inversions"], 1)
        self.assertEqual(counts["anchored_pairs"], 1)
        self.assertEqual(details["alignment"]["matches"][0]["method"], "fuzzy")
        self.assertEqual(details["alignment"]["matches"][1]["start"], 0)

    def test_refusal_and_intersection(self):
        unit = {"id": "label", "text": "The entire panel is shown."}
        _, returned = measure([unit], unit["text"], False)
        counts, refusal = measure([unit], "", True)
        self.assertIsNone(counts["matched_cer"])
        self.assertEqual(counts["character_coverage"], 0)
        self.assertEqual(counts["refused_units"], 1)
        self.assertEqual(counts["unresolved_units"], 0)
        common = intersection([unit], {"baseline": returned, "candidate": refusal})
        self.assertEqual(common["chars"], 0)
        self.assertIsNone(common["baseline"]["cer"])

    def test_repetition_is_visible_when_alignment_is_ambiguous(self):
        phrase = "The same line has repeated."
        counts, _ = measure([{"id": "line", "text": phrase}], f"{phrase} {phrase}", False)
        self.assertEqual(counts["matched_units"], 0)
        self.assertEqual(counts["unresolved_units"], 1)
        self.assertEqual(counts["exact_duplicate_output_chars"], len(phrase))

    def test_duplicate_signal_recognizes_occurrences_inside_other_units(self):
        units = [{"id": "label", "text": "Test"}, {"id": "body", "text": "Test new case"}]
        counts, _ = measure(units, "Test Test new case", False)
        self.assertEqual(counts["exact_duplicate_output_chars"], 0)

    def test_common_order_uses_same_pairs_and_ignores_unshared_units(self):
        units = [{"id": name, "text": name} for name in ("A", "B", "C")]
        _, left = measure(units, "A C B", False)
        _, right = measure(units, "C A", False)
        common = intersection(units, {"baseline": left, "candidate": right})
        self.assertEqual(common["anchored_pairs"], 1)
        self.assertEqual(common["baseline"]["inversions"], 0)
        self.assertEqual(common["candidate"]["inversions"], 1)

    def test_inventory_preserves_multiplicity_case_and_punctuation(self):
        self.assertEqual(inventory("One one one two.", "two one One one one"), {
            "required_tokens": 4,
            "output_tokens": 5,
            "shared_tokens": 3,
        })

    def test_repeated_units_contribute_content_without_positional_identity(self):
        repeated = "The same line has repeated."
        units = [{"id": str(i), "text": text} for i, text in enumerate(
            (repeated, "Chapter two", repeated, "Chapter three")
        )]
        counts, left = measure(units, f"{repeated} Chapter two {repeated} Chapter three", False)
        _, right = measure(units, f"{repeated} Chapter three {repeated} Chapter two", False)
        self.assertEqual(counts["matched_units"], 4)
        self.assertEqual(counts["anchored_pairs"], 1)
        common = intersection(units, {"baseline": left, "candidate": right})
        self.assertEqual(common["units"], 4)
        self.assertEqual(common["anchored_pairs"], 1)
        self.assertEqual(common["candidate"]["inversions"], 1)
