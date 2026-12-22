"""Controls for large raster losses and benign equation layout changes."""

from importlib.util import find_spec
import unittest

from PIL import Image, ImageDraw, ImageFont, ImageOps

from reflowbench.visual_match import raster

if find_spec("numpy"):
    from reflowbench.display_crop import evidence


def _render(lines, *, gap=46, align="center"):
    image = Image.new("RGB", (830, 55 + len(lines) * gap), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=30)
    for index, line in enumerate(lines):
        left = (image.width - draw.textlength(line, font=font)) // 2 if align == "center" else 20
        draw.text((left, 20 + index * gap), line, font=font, fill="black")
    return image


def _source(identifier, image):
    return ({"id": identifier}, raster(image, keep_pixels=True))


def _candidate(identifier, image):
    return ({"image_id": identifier}, raster(image, keep_pixels=True))


@unittest.skipUnless(find_spec("numpy"), "requires the display-crop extra")
class DisplayCropTests(unittest.TestCase):
    lines = ("a(t) = 4t - (t + 2) / 53", "b(t) = 2t + 3.1429t^3 + 0.5772t^5",
             "c(t) = 1.3247t + 0.6931t^3", "d(t) = 2.7183t - 1.2021t^3",
             "e(t) = (1 - 2t) / (1 + 9t^2)", "f(t) = 5t + 1.6180t^2 - 9t^4")

    def test_rescaled_truncated_strip(self):
        source = _render(self.lines)
        cropped = source.crop((0, 74, source.width, 131))
        rescaled = cropped.resize((1245, 85), Image.Resampling.BICUBIC)
        result = evidence([_source("a", source)], [_candidate("x", rescaled)])
        self.assertEqual(set(result["a"]), {"x"})
        self.assertLess(result["a"]["x"]["retained_ink_fraction"], 0.45)

    def test_rotation_of_cut(self):
        source = _render(self.lines)
        cropped = source.crop((0, 74, source.width, 131))
        result = evidence(
            [_source("a", source.transpose(Image.Transpose.TRANSPOSE))],
            [_candidate("x", cropped.transpose(Image.Transpose.TRANSPOSE))],
        )
        self.assertEqual(set(result["a"]), {"x"})

    def test_complete_alternate_layouts_and_padding(self):
        source = _render(self.lines)
        with_padding = ImageOps.expand(source, (3, 21, 84, 1), fill="white")
        self.assertEqual(evidence([_source("a", source)], [
            _candidate("tight", source.crop(ImageOps.invert(source).getbbox())),
            _candidate("pad", with_padding),
            _candidate("left", _render(self.lines, gap=32, align="left")),
            _candidate("wrapped", _render(self.lines[:1] + tuple(self.lines[1].split(" + ", 1))
                                           + self.lines[2:], gap=32, align="left")),
        ]), {})

    def test_same_strip_in_two_sources_is_ambiguous(self):
        source = _render(self.lines)
        other = source.copy()
        draw = ImageDraw.Draw(other)
        draw.rectangle((0, 170, source.width, source.height), fill="white")
        draw.text((220, 200), "Another expression with the same middle lines",
                  font=ImageFont.load_default(size=30), fill="black")
        cropped = source.crop((0, 74, source.width, 131))
        self.assertEqual(evidence([_source("a", source), _source("b", other)],
                                  [_candidate("x", cropped)]), {})

    def test_standalone_source_for_the_same_raster_prevents_misattribution(self):
        source = _render(self.lines)
        clipped = source.crop((0, 74, source.width, 131))
        self.assertEqual(evidence([_source("multiline", source), _source("standalone", clipped)],
                                  [_candidate("x", clipped)]), {})

    def test_complete_copy_suppresses_a_truncated_duplicate(self):
        source = _render(self.lines)
        clipped = source.crop((0, 74, source.width, 131))
        rescaled = ImageOps.expand(source.resize((622, 245)), (3, 21, 84, 1), fill="white")
        for complete in (source, rescaled):
            with self.subTest(size=complete.size):
                self.assertEqual(evidence([_source("a", source)], [
                    _candidate("clip", clipped), _candidate("complete", complete),
                ]), {})

    def test_crop_duplicates_remain_evidence_of_one_equation(self):
        source = _render(self.lines)
        clipped = source.crop((0, 74, source.width, 131))
        result = evidence([_source("a", source)], [
            _candidate("first", clipped), _candidate("second", clipped),
        ])
        self.assertEqual(set(result), {"a"})
        self.assertEqual(set(result["a"]), {"first", "second"})


if __name__ == "__main__":
    unittest.main()
