from unittest import TestCase

from scripts.story_coverage import language_labels, reconcile, reference_counts


class StoryCoverageTests(TestCase):
    def test_language_comes_from_reference_labels_or_monolingual_metadata(self):
        nodes = [{"id": "page-2-ar", "text": "Synthetic passage"},
                 {"id": "page-2-en", "text": "مثال"}]
        self.assertEqual(language_labels(nodes, ["ar", "en"]),
                         {"page-2-ar": "ar", "page-2-en": "en"})
        self.assertEqual(language_labels([{"id": "paragraph-1"}], ["crk"]),
                         {"paragraph-1": "crk"})
        with self.assertRaisesRegex(ValueError, "Invalid story language"):
            language_labels([{"id": "paragraph-1"}], ["ar", "en"])

    def test_reference_counts_keep_both_evidence_types_and_exclusions(self):
        labels = {"page-2-ar": "ar", "page-2-en": "en"}
        groups, other = reference_counts(labels, {
            "ar_linked_edition_page": 1, "en_pdf_text": 1,
            "ar_excluded_unconfirmed": 2, "fr_excluded_unconfirmed": 3,
        }, ["ar", "en"])
        self.assertEqual(groups, {
            "ar": {"pdf_text": 0, "publisher_only": 1, "excluded_unconfirmed": 2},
            "en": {"pdf_text": 1, "publisher_only": 0, "excluded_unconfirmed": 0},
        })
        self.assertEqual(other, {"fr": 3})
        with self.assertRaisesRegex(ValueError, "Reference counts differ"):
            reference_counts(labels, {}, ["ar", "en"])

    def test_reconciliation_keeps_unknown_fail_and_refusal_distinct(self):
        labels = {"one": "ar", "two": "ar", "three": "en"}
        pairs = {"one": ("unknown", "failed"), "two": ("unknown", "unknown"),
                 "three": ("passed", "passed")}
        record = {
            "before": {"prose": {"expected": 3, "passed": 1, "failed": 0, "unknown": 2}},
            "after": {"prose": {"expected": 3, "passed": 1, "failed": 1, "unknown": 1}},
            "unavailable": {"prose": 0},
        }
        self.assertEqual(reconcile(record, labels, pairs, "returned", "story/tool"),
                         {"ar": {"failed": 1, "unknown": 1}, "en": {"passed": 1}})
        record["after"]["prose"]["failed"] = 0
        with self.assertRaisesRegex(ValueError, "Paired after"):
            reconcile(record, labels, pairs, "returned", "story/tool")

        empty = {"prose": {"expected": 0, "passed": 0, "failed": 0, "unknown": 0}}
        record = {"before": empty, "after": empty, "unavailable": {"prose": 3}}
        self.assertEqual(reconcile(record, labels, {}, "refused", "story/tool"),
                         {"ar": {"refused": 2}, "en": {"refused": 1}})
        record["unavailable"]["prose"] = 2
        with self.assertRaisesRegex(ValueError, "Paired unavailable"):
            reconcile(record, labels, {}, "refused", "story/tool")
