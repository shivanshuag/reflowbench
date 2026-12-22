from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from io import BytesIO

from reflowbench.raster_calibration import score
from test_object_calibration import make_epub

try:
    import pymupdf
    from PIL import Image
except ImportError:
    pymupdf = None


@unittest.skipIf(pymupdf is None, "review dependencies are unavailable")
class RasterCalibrationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name)
        self.pdf = self.path / "sample.pdf"
        bounds = [(0.1, 0.1, 0.4, 0.4), (0.55, 0.55, 0.85, 0.85)]
        self.graph = {"nodes": [
            {"id": f"figure-{i}", "kind": "figure", "page": 1, "bbox": list(bbox),
             "element_review": {"status": "accepted", "observation": {
                 "status": "confirmed", "page": 1, "bbox": list(bbox),
             }}, "equivalent": f"Pattern {i}", "captions": [f"caption-{i}"]}
            for i, bbox in enumerate(bounds, 1)
        ] + [
            {"kind": "caption", "id": f"caption-{i}", "text": f"Figure {i}. Pattern description"}
            for i in (1, 2)
        ]}
        clips = [pymupdf.Rect(*(x * 200 for x in bbox)) for bbox in bounds]
        self.assets = {}
        with pymupdf.open() as doc:
            page = doc.new_page(width=200, height=200)
            page.draw_rect(clips[0], color=None, fill=(0.9, 0, 0))
            page.draw_circle((42, 43), 14, color=None, fill=(0, 1, 0))
            page.draw_rect(clips[1], color=None, fill=(0, 0, 0.7))
            page.draw_line((116, 117), (158, 155), color=(1, 1, 1), width=6)
            doc.save(self.pdf)
            for i, clip in enumerate(clips, 1):
                pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=clip, colorspace=pymupdf.csRGB)
                self.assets[f"pattern-{i}.png"] = pix.tobytes("png")
            pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2),
                                  clip=pymupdf.Rect(20, 20, 55, 80), colorspace=pymupdf.csRGB)
            self.assets["clipped.png"] = pix.tobytes("png")

    def report(self, first, second):
        body = ('<figure><img src="' + first + '" alt="Pattern 1"/>'
                '<figcaption>Figure 1. Pattern description</figcaption></figure>'
                '<figure><img src="' + second + '" alt="Pattern 2"/>'
                '<figcaption>Figure 2. Pattern description</figcaption></figure>')
        epub = make_epub(self.path / "sample.epub", body, self.assets)
        return score(epub, self.graph, self.pdf)["categories"]["figure"]

    def test_matching_and_swapped_images_with_unchanged_metadata(self):
        correct = self.report("pattern-1.png", "pattern-2.png")
        self.assertEqual(correct["raster_match"]["exact_pixels"], 2)
        self.assertEqual(correct["labels_on_matched_rasters"]["agree"], 2)
        swapped = self.report("pattern-2.png", "pattern-1.png")
        self.assertEqual(swapped["raster_match"]["exact_pixels"], 2)
        self.assertEqual(swapped["labels_on_matched_rasters"]["disagree"], 2)

    def test_clipped_image_cannot_count_as_identity(self):
        report = self.report("clipped.png", "pattern-2.png")
        self.assertEqual(report["raster_match"]["exact_pixels"], 1)
        self.assertEqual(report["raster_match"]["unique_similarity"], 0)
        self.assertEqual(report["labels_on_matched_rasters"]["agree"], 1)

    def test_exact_intrinsic_image_when_crop_covers_only_the_bitmap(self):
        bitmap = Image.new("RGB", (95, 70), "purple")
        bitmap.paste("yellow", (15, 20, 40, 38))
        output = BytesIO()
        bitmap.save(output, "PNG")
        raw = output.getvalue()
        with pymupdf.open() as doc:
            page = doc.new_page(width=200, height=200)
            page.insert_image(pymupdf.Rect(20, 20, 80, 80), stream=raw, keep_proportion=False)
            path = self.path / "embedded.pdf"
            doc.save(path)
        body = ('<p><img src="original.png"/></p>'
                '<p>Figure 1. Pattern description</p>')
        epub = make_epub(self.path / "sample.epub", body, {"original.png": raw})
        result = score(epub, self.graph, path)["categories"]["figure"]
        self.assertEqual(result["standalone_source_images"], 1)
        self.assertEqual(result["raster_match"]["exact_pixels"], 1)
        self.assertEqual(result["labels_on_matched_rasters"]["agree"], 1)
