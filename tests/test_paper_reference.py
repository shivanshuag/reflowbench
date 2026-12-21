import unittest
from xml.etree import ElementTree as ET

from scripts.paper_reference import indexed_paths, text


class PaperReferenceTests(unittest.TestCase):
    def test_mixed_content_uses_semantic_formula_once(self):
        paragraph = ET.fromstring("""
          <p>Given <italic>x</italic><sub>0</sub>, then <inline-formula>
            <alternatives>
              <graphic/>
              <math xmlns="http://www.w3.org/1998/Math/MathML">
                <mfrac><msup><mi>x</mi><mn>2</mn></msup><mi>y</mi></mfrac>
              </math>
            </alternatives>
          </inline-formula> follows.</p>
        """)
        self.assertEqual(text(paragraph), "Given x_{0}, then (x^{2})/(y) follows.")
        self.assertEqual(indexed_paths(paragraph)[paragraph.find("sub")], "/p/sub[1]")
