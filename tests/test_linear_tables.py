from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.epub import _value
from reflowbench.linear_tables import locate, score
from reflowbench.semantic_score import Spine, _read
from test_object_calibration import make_epub

MARKER = "https://example.com/identifier/weather-grid"
TITLE = "Table 1. Station measurements by direction"


def reference():
    return {"nodes": [
        {"kind": "table", "id": "measurements", "captions": ["caption"], "rows": [
            [{"text": "tx", "role": "column-header"}, {"text": "North", "role": "column-header"},
             {"text": "South", "role": "column-header"}],
            [{"text": "Snow", "role": "row-header"}, {"text": "−1.25×10−3", "role": "cell"},
             {"text": "12", "role": "cell"}],
        ], "transcription": [["t / x", "North", "South"], ["Snow", "−1.25×10−3", "12"]]},
        {"kind": "caption", "id": "caption", "text": TITLE, "links": [{"href": MARKER}]},
    ]}


def sequence(values):
    return "".join(f"<p>{value}</p>" for value in values)


class LinearTablesTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "chapter.epub"

    def test_unique_bounded_sequence_locates_original_markup(self):
        body = sequence(["Table 1. Station measurements", "by direction", "t", "x", "North",
                         "South", "Snow", "−1.25 × 10<sup>−3</sup>", "12", MARKER])
        epub = make_epub(self.path, body)
        result = score(epub, reference())
        self.assertEqual(result["fixed_sequence_tables"]["pass"], 1)
        self.assertEqual(result["ordered_cell_values"]["pass"], 6)
        self.assertEqual(result["split_corner_cells"], 1)
        slots = locate(Spine(_read(epub)[0]), reference())["measurements"]
        self.assertEqual([_value(node) for node in slots[0, 0]], ["t", "x"])
        self.assertEqual(slots[1, 1][0].find("{*}sup").text, "−3")

    def test_swapped_slots_and_wrong_math_remain_located(self):
        body = sequence([TITLE, "tx", "North", "South", "Snow", "12", "−1.25 × 10−4", MARKER])
        epub = make_epub(self.path, body)
        slots = locate(Spine(_read(epub)[0]), reference())["measurements"]
        self.assertEqual(_value(slots[1, 1][0]), "12")
        result = score(epub, reference())
        self.assertEqual(result["fixed_sequence_tables"]["fail"], 1)
        self.assertEqual(result["ordered_cell_values"]["fail"], 2)

    def test_missing_or_ambiguous_boundaries_are_unassessed(self):
        values = ["tx", "North", "South", "Snow", "-0.00125", "12"]
        for tokens in ([TITLE, *values], [TITLE, *values, MARKER, MARKER],
                       [TITLE, TITLE, *values, MARKER],
                       [TITLE, *values[:-1], MARKER], [TITLE, " ".join(values), MARKER]):
            with self.subTest(tokens=tokens):
                result = score(make_epub(self.path, sequence(tokens)), reference())
                self.assertEqual(result["fixed_sequence_tables"]["unassessed"], 1)
                self.assertEqual(result["ordered_cell_values"]["unassessed"], 6)

    def test_semantic_table_is_outside_the_linear_probe(self):
        contents = "".join(f"<td><p>{value}</p></td>" for value in ("tx", "North", "South"))
        body = f'<table><caption>{TITLE}</caption><tr>{contents}</tr></table><p>{MARKER}</p>'
        result = score(make_epub(self.path, body), reference())
        self.assertEqual(result["fixed_sequence_tables"]["unassessed"], 1)
