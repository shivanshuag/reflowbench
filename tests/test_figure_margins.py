import unittest

try:
    from PIL import Image, ImageDraw, ImageOps
except ImportError as exc:
    raise unittest.SkipTest("Pillow is required for the figure margin tests") from exc

from reflowbench.figure_margins import diagnose
from reflowbench.visual_match import match, raster


def figure():
    image = Image.new("RGB", (250, 180), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 249, 179), outline="black", width=4)
    draw.line([(12, 120), (44, 140), (90, 51), (158, 80), (225, 25)], fill="blue", width=7)
    return image


def with_strip(main, *, width=180):
    result = Image.new("RGB", (main.width, main.height + 118), "white")
    result.paste(main, (0, 118))
    draw = ImageDraw.Draw(result)
    draw.rectangle((10, 2, width, 5), fill="black")
    draw.rectangle((10, 9, width, 13), fill="black")
    return result


class FigureMarginsTest(unittest.TestCase):
    def assess(self, reference, candidates, *, other_reference=None):
        references = [({"node": "figure"}, raster(reference), None)]
        if other_reference is not None:
            references.append(({"node": "other"}, raster(other_reference), None))
        images = [({"image_id": str(index)}, raster(candidate, keep_pixels=True))
                  for index, candidate in enumerate(candidates)]
        baseline = {row["node"]: row for row in
                    match([(record, ref) for record, ref, _ in references], images)}
        self.assertEqual(baseline["figure"]["status"], "no_plausible_raster")
        findings = diagnose(references, images, baseline)
        self.assertEqual(baseline["figure"]["status"], "no_plausible_raster")
        return findings["figure"]

    def test_separate_strip_in_each_orientation(self):
        reference = figure()
        candidate = with_strip(reference)
        for transform, edge in ((None, "top"), (Image.Transpose.ROTATE_90, "left"),
                                (Image.Transpose.ROTATE_180, "bottom"),
                                (Image.Transpose.ROTATE_270, "right")):
            with self.subTest(edge=edge):
                main = reference if transform is None else reference.transpose(transform)
                image = candidate if transform is None else candidate.transpose(transform)
                result = self.assess(main, [image])
                self.assertEqual(result["outcome"], "suggest_review")
                self.assertEqual(result["edge"], edge)
                self.assertEqual(result["method"], "exact_pixels")

    def test_removed_panel(self):
        main = figure()
        reference = ImageOps.expand(main, border=(0, 0, 0, 120), fill="white")
        ImageDraw.Draw(reference).rectangle((0, 205, 249, 296), fill="green")
        self.assertEqual(self.assess(reference, [with_strip(main)])["outcome"], "no_candidate")

    def test_removed_legend(self):
        main = figure()
        reference = main.copy()
        draw = ImageDraw.Draw(reference)
        draw.rectangle((170, 128, 225, 160), outline="black", width=2)
        for y, color in ((135, "red"), (143, "blue"), (151, "green")):
            draw.line((177, y, 192, y), fill=color, width=2)
            draw.line((200, y, 220, y), fill="black", width=2)
        self.assertEqual(self.assess(reference, [with_strip(main)])["outcome"], "no_candidate")

    def test_unrelated_image(self):
        unrelated = Image.new("RGB", figure().size, "green")
        self.assertEqual(self.assess(figure(), [with_strip(unrelated)])["outcome"], "no_candidate")

    def test_small_side_marks(self):
        main = figure()
        candidate = with_strip(main, width=26).transpose(Image.Transpose.ROTATE_90)
        self.assertEqual(self.assess(main.transpose(Image.Transpose.ROTATE_90), [candidate])["outcome"],
                         "no_candidate")

    def test_duplicate_or_competing_occurrences(self):
        main = figure()
        candidate = with_strip(main)
        for alternate in (candidate, with_strip(main, width=200)):
            self.assertEqual(self.assess(main, [candidate, alternate])["outcome"], "ambiguous_candidate")

    def test_multiple_reference_claims(self):
        main = figure()
        self.assertEqual(self.assess(main, [with_strip(main)], other_reference=main)["outcome"],
                         "ambiguous_candidate")

    def test_preexisting_claim(self):
        main = figure()
        candidate = with_strip(main)
        self.assertEqual(self.assess(main, [candidate], other_reference=candidate)["outcome"],
                         "claimed_candidate")
