"""Regression coverage for the opt-in padded display-raster diagnosis."""

from importlib.util import find_spec
import unittest

if all(find_spec(package) for package in ("numpy", "PIL", "pymupdf", "typst")):
    from PIL import Image

    from reflowbench import display_crop, visual_match
    from scripts import crop_transfer
else:
    crop_transfer = None


@unittest.skipUnless(crop_transfer, "requires the display-crop and fixtures extras")
class CropTransferTests(unittest.TestCase):
    def test_padded_severe_cut_in_epub(self):
        _, document = next(crop_transfer._documents())
        image = crop_transfer._render(document.expression, document.source_style, 2)
        crop, retained = crop_transfer._clip(image, document.axis, document.start)
        reference = [({"id": "formula"}, visual_match.raster(image, keep_pixels=True))]
        padded = crop_transfer._pad(crop, 18)
        self.assertLess(retained, 0.45)

        self.assertEqual(display_crop.score(crop_transfer._epub((padded,)), reference, 1)
                         ["flagged_equations"], {})
        enhanced = display_crop.score(crop_transfer._epub((padded, padded)), reference, 1,
                                      include_padded=True)
        self.assertEqual(enhanced["possible_severe_crop"], 1)
        self.assertEqual(enhanced["spine_rasters_examined"], 2)
        self.assertEqual(set(enhanced["flagged_equations"]["formula"]), {"1:3", "1:5"})

        complete = crop_transfer._pad(crop_transfer._tight(image), 25)
        self.assertEqual(display_crop.score(crop_transfer._epub((padded, complete)), reference, 1,
                                            include_padded=True)["flagged_equations"], {})

    def test_thin_ink_in_padding_abstains(self):
        image = Image.new("RGB", (80, 40), "white")
        image.paste("black", (10, 20, 60, 21))
        reference = [({"id": "source"}, visual_match.raster(image, keep_pixels=True))]
        for option in (False, True):
            self.assertEqual(display_crop.score(crop_transfer._epub((image,)), reference, 1,
                                                include_padded=option)["flagged_equations"], {})

    def test_distinguishes_missed_defects_and_wrong_obligation_flags(self):
        rows = [{"expected": "crop", "legacy_crop_flags": [], "padded_crop_flags": ["formula"],
                 "visual_crop_flags": [], "visual_content_flags": []},
                {"expected": "faithful", "legacy_crop_flags": ["formula"],
                 "padded_crop_flags": ["distractor"], "visual_crop_flags": [],
                 "visual_content_flags": ["formula"]},
                {"expected": "replacement", "legacy_crop_flags": [], "padded_crop_flags": [],
                 "visual_crop_flags": [], "visual_content_flags": []}]
        diagnostics = crop_transfer._counts([{"cases": rows}])["diagnostics"]
        self.assertEqual(diagnostics["legacy_crop_flags"]["missed_defects"], 1)
        self.assertEqual(diagnostics["legacy_crop_flags"]["faithful_false_flags"], 1)
        self.assertEqual(diagnostics["padded_crop_flags"]["true_flags"], 1)
        self.assertEqual(diagnostics["padded_crop_flags"]["wrong_obligation_flags"], 1)
        self.assertEqual(diagnostics["visual_content_flags"]["missed_defects"], 1)


if __name__ == "__main__":
    unittest.main()
