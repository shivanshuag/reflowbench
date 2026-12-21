from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from reflowbench.reading_text import score_text
from tests.test_layer_content import make_epub


class ReadingTextTest(unittest.TestCase):
    def score(self, content, specs):
        policies, nodes = {}, []
        for index, (text, kind, quota, transforms) in enumerate(specs):
            key = str(index)
            nodes.append({"id": key, "text": text, "kind": kind})
            policies[key] = {"occurrences": quota, "severity": "major",
                             "transforms": transforms, "representations": ["text"]}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.epub"
            make_epub(path, content)
            return score_text(path, {"nodes": nodes}, {"policies": policies})

    def test_equivalent_literal_text(self):
        result = self.score(
            '<p>Re\u00adflow</p>'
            '<p>café <em>au lait</em><a role="doc-noteref" href="#n">1</a>.</p>'
            '<aside role="doc-footnote" id="n">The complete note.</aside>',
            [('Reflow', 'paragraph', 1, ['soft-hyphen-removal']),
             ('café au lait.', 'paragraph', 1, []),
             ('The complete note.', 'note', 1, [])])
        self.assertEqual((result["expected"], result["passed"], result["failed"]), (3, 3, 0))

    def test_damaged_and_ambiguous_remain_separate(self):
        passage = "The precise legal amount is −2 and the rest of this sentence is required."
        result = self.score(
            '<p>The precise legal amount is -2 and the rest of this sentence is required.</p>'
            '<p>كتاب</p><p>Repeat.</p><p>Repeat.</p><p>Repeat.</p>'
            '<p>Running page number</p>',
            [(passage, 'paragraph', 1, []),
             ('كِتاب', 'paragraph', 1, []),
             ('Repeat.', 'paragraph', 2, []),
             ('Running page number', 'exclude', 0, []),
             ('−2', 'inline-math', 1, [])])
        self.assertEqual((result["expected"], result["passed"], result["failed"],
                          result["unknown"]), (4, 2, 1, 1))
        self.assertEqual(result["surplus_candidates"], 1)
        self.assertEqual(result["furniture_candidates"], 1)

    def test_broken_noteref_and_hidden_objects_do_not_supply_text(self):
        result = self.score(
            '<p>Keep these words<a role="doc-noteref" href="#missing">1</a> together.</p>'
            '<p hidden="">Hidden content.</p><svg><text>Image text</text></svg>'
            '<math><mi>Math content</mi></math><p>Some wo\u00adrd</p>',
            [(text, 'paragraph', 1, []) for text in
             ('Keep these words together.', 'Hidden content.', 'Image text',
              'Math content', 'Some word')])
        self.assertEqual(result["passed"], 0)
        self.assertEqual(result["unknown"], 5)

    def test_ambiguous_partial_is_unknown(self):
        result = self.score(
            '<p>These exact opening words stopped here.</p>'
            '<p>These exact opening words continued elsewhere.</p>',
            [('These exact opening words lead to a complete passage.',
              'paragraph', 1, [])])
        self.assertEqual(result["unknown"], 1)


    def test_shared_opening_and_nontext_substitutions_are_unknown(self):
        passage = 'Some shared opening words establish the exact very long value of 31 in this statement.'
        specs = [(passage, 'paragraph', 1, [])]
        for content in (
            '<p>Some shared opening words establish a different value entirely.</p>',
            '<p>Some shared opening words establish the exact very long value of '
            '<math><mn>31</mn></math> in this statement.</p>',
            '<p>Some shared opening words establish the exact very long value of '
            '<img alt="31"/> in this statement.</p>',
        ):
            with self.subTest(content=content):
                self.assertEqual(self.score(content, specs)["unknown"], 1)


    def test_passage_split_at_spine_seam_is_unknown(self):
        roots = {
            "first.xhtml": ET.fromstring(
                "<body><p>The first half of this passage appears at the end</p></body>"),
            "second.xhtml": ET.fromstring(
                "<body><p>of a chapter and continues in the next one.</p></body>"),
        }
        with patch("reflowbench.reading_text._read", return_value=(roots, [])):
            result = self.score(
                "", [("The first half of this passage appears at the end of "
                      "a chapter and continues in the next one.", "paragraph", 1, [])])
        self.assertEqual((result["passed"], result["failed"], result["unknown"]), (0, 0, 1))
