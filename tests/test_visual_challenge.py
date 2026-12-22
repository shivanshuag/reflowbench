from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_object_calibration import make_epub

try:
    import pymupdf
    from PIL import Image, ImageDraw

    from reflowbench import visual_challenge
except ImportError:
    pymupdf = None


@unittest.skipIf(pymupdf is None, "review dependencies are unavailable")
class VisualChallengeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name)
        self.pdf = self.path / "source.pdf"
        self.graph = {"nodes": []}
        self.images = {}
        with pymupdf.open() as doc:
            page = doc.new_page(width=200, height=200)
            for i, (kind, body) in enumerate((
                ("figure", "A green and red figure"),
                ("figure", "A purple and orange figure"),
                ("display-math", "x = y + z"),
                ("display-math", "u = v - w"),
            ), 1):
                clip = pymupdf.Rect(20, 40 * (i - 1) + 10, 180, 40 * (i - 1) + 40)
                if kind == "figure":
                    page.draw_rect(clip + (2, 2, -2, -2), color=None, fill=(0.1 * i, 0.6, 0.4))
                    page.draw_circle((60, clip.y0 + 17), 11, color=None, fill=(0.7, 0.1 * i, 0.2))
                page.insert_text((30, clip.y0 + 18), body, fontsize=16)
                bbox = [x / 200 for x in clip]
                self.graph["nodes"].append({
                    "page": 1, "kind": kind, "id": str(i), "bbox": bbox,
                    "label": str(i) if kind == "display-math" else "",
                    "equivalent": f"Figure {i}. {body}" if kind == "figure" else "",
                    "element_review": {"status": "confirmed", "observation": {
                        "status": "confirmed", "page": 1, "bbox": bbox,
                    }},
                })
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=clip, colorspace=pymupdf.csRGB)
                self.images[i] = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            doc.save(self.pdf)
        self.source = visual_challenge.references(self.pdf, self.graph)

    def report(self, changes=None, labels=(1, 2, 3, 4), repeat=False):
        assets, body = {}, []
        changes = changes or {}
        for index, label in enumerate(labels, 1):
            image = changes.get(index, self.images[index])
            content = BytesIO()
            image.save(content, "PNG")
            assets[f"{index}.png"] = content.getvalue()
            node = self.graph["nodes"][label - 1]
            if node["kind"] == "figure":
                body.append(f'<figure><img src="{index}.png"/><figcaption>{node["equivalent"]}'
                            '</figcaption></figure>')
            else:
                body.append(f'<p><img src="{index}.png" alt="Equation ({label})"/></p>')
        if repeat:
            body.append('<p><img src="1.png"/></p>')
        epub = make_epub(self.path / "candidate.epub", "".join(body), assets)
        result = visual_challenge.score(epub, self.graph, self.source)
        return {row["id"]: (row["pixels"], row["label"]) for row in result["results"]}

    def test_swapped_figure_and_equation_labels_keep_pixel_identity(self):
        self.assertEqual(set(self.report().values()), {("exact_pixels", "agrees")})
        self.assertEqual(set(self.report(labels=(2, 1, 4, 3)).values()), {("exact_pixels", "disagrees")})

    def test_crop_and_missing_equation_chunk(self):
        figure = self.images[1].crop((0, 0, 239, 60))
        equation = self.images[3].copy()
        ImageDraw.Draw(equation).rectangle((63, 0, 91, 59), fill="white")
        result = self.report({1: figure, 3: equation})
        self.assertEqual(result["1"], ("cropped_pixels", "agrees"))
        self.assertEqual(result["3"], ("blanked_pixels", "agrees"))
        self.assertEqual(result["2"], ("exact_pixels", "agrees"))
        self.assertEqual(result["4"], ("exact_pixels", "agrees"))

    def test_white_margins_integer_upscale_and_reencoded_png(self):
        figure = Image.new("RGBA", (350, 87))
        figure.paste(self.images[1], (8, 11))
        equation = self.images[3].resize((640, 120), Image.Resampling.NEAREST)
        result = self.report({1: figure, 3: equation})
        self.assertEqual(result["1"], ("equivalent_pixels", "agrees"))
        self.assertEqual(result["3"], ("equivalent_pixels", "agrees"))

    def test_unrelated_pixels_and_duplicate_occurrences_are_inconclusive(self):
        canvas = Image.new("RGB", self.images[3].size, "orange")
        result = self.report({3: canvas}, repeat=True)
        self.assertEqual(result["1"], ("ambiguous", "unassessed"))
        self.assertEqual(result["3"], ("unassessed", "unassessed"))
