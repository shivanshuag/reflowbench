import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("align_stories", ROOT / "scripts" / "align_stories.py")
script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(script)
page_checks = script.page_checks


class StoryAlignmentTests(unittest.TestCase):
    def test_missing_line(self):
        checks = page_checks(("First\nSecond", "English"), ("First", "English"))
        self.assertFalse(checks["original"]["nfc"])

    def test_missing_zwnj(self):
        checks = page_checks(("می‌دَهَد", "English"), ("میدَهَد", "English"))
        self.assertFalse(checks["original"]["nfc"])
        self.assertEqual(checks["original"]["publisher_format_marks"], {"U+200C": 1})
        self.assertTrue(checks["original"]["nfc_without_format_marks"])

    def test_swapped_roles_and_pages(self):
        pairs = [("A", "English A"), ("B", "English B")]
        for wrong_pair in (pairs[0][::-1], pairs[1]):
            with self.subTest(wrong_pair=wrong_pair):
                self.assertFalse(any(check["nfc"] for check in page_checks(pairs[0], wrong_pair).values()))
