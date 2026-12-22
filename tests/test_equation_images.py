"""Exercise equation image leads with explicit and missing position evidence."""

from importlib.util import find_spec
import unittest

if all(find_spec(package) for package in ("numpy", "PIL", "pymupdf", "typst")):
    from reflowbench import equation_images, visual_match
    from scripts import crop_transfer
else:
    crop_transfer = None


@unittest.skipUnless(crop_transfer, "requires the display-crop and fixtures extras")
class EquationImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, document = next(crop_transfer._documents())
        cls.references, cases, _ = crop_transfer._cases(document, crop_transfer._FONT)
        cls.cases = {name: rasters for name, _, rasters in cases}

    def images(self, name):
        epub = crop_transfer._epub(self.cases[name])
        images, issues = visual_match.spine_images(epub, keep_pixels=True)
        self.assertEqual(issues, [])
        return images

    def test_local_change_is_visible_in_unanchored_inventory(self):
        images = self.images("local_substitution")
        rows = equation_images.diagnose(self.references, images)
        self.assertEqual(set(rows), {"formula"})
        self.assertEqual(rows["formula"]["kind"], "possible_close_substitution")
        self.assertEqual(rows["formula"]["position"], "unanchored")

    def test_wholesale_change_requires_an_independent_anchor(self):
        images = self.images("wrong_formula")
        self.assertEqual(equation_images.diagnose(self.references, images), {})
        anchors = {"formula": images[0][0]["image_id"]}
        rows = equation_images.diagnose(self.references, images, anchors=anchors)
        self.assertEqual(set(rows), {"formula"})
        self.assertEqual(rows["formula"]["kind"], "possible_wholesale_replacement")
        self.assertEqual(rows["formula"]["position"], "anchored")

    def test_faithful_typography_and_a_source_fragment_abstain(self):
        for variant in ("changed_font", "changed_spacing", "changed_scale", "clipped_padded"):
            with self.subTest(variant=variant):
                images = self.images(variant)
                anchors = {"formula": images[0][0]["image_id"]}
                self.assertEqual(equation_images.diagnose(self.references, images, anchors=anchors), {})


if __name__ == "__main__":
    unittest.main()
