import hashlib
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from reflowbench.equations import evaluate
from reflowbench.math_evidence import _markup


MATH = '<math xmlns="http://www.w3.org/1998/Math/MathML" {}>{}</math>'
SCRIPT = "<msub><mi>x</mi><mn>2</mn></msub>"
MATRIX = "<mtable><mtr><mtd><mn>1</mn></mtd><mtd><mn>2</mn></mtd></mtr></mtable>"
CONTAINER = '<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>'
PACKAGE = """<package><manifest>
<item id="a" href="text.xhtml" media-type="application/xhtml+xml"/>
<item id="i" href="formula.svg" media-type="image/svg+xml"/>
</manifest><spine><itemref idref="a"/></spine></package>"""
IMAGE = b'<svg xmlns="http://www.w3.org/2000/svg"><text>x</text></svg>'


def source(label, expression=None, mode="inline-math", graphics=()):
    return {
        "source": {"path": f"/body/{label}", "id": label}, "type": mode,
        "context": [], "graphics": list(graphics),
        "mathml": [{"markup": _markup(ET.fromstring(MATH.format("", expression)))}]
        if expression else [],
    }


class EquationTests(unittest.TestCase):
    def result(self, body, formulas, image=IMAGE, *, png=False):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "book.epub"
            with ZipFile(path, "w") as archive:
                archive.writestr("META-INF/container.xml", CONTAINER)
                package = PACKAGE
                asset_name = "formula.svg"
                if png:
                    asset_name = "formula.png"
                    package = package.replace("formula.svg", asset_name).replace("image/svg+xml", "image/png")
                archive.writestr("OPS/book.opf", package)
                archive.writestr("OPS/text.xhtml",
                    '<html xmlns="http://www.w3.org/1999/xhtml"><body>' + body + "</body></html>")
                if image is not None:
                    archive.writestr(f"OPS/{asset_name}", image)
            return evaluate(path, {"format_version": 1, "formulas": formulas})

    def test_structure_and_wrappers(self):
        expected = [source("one", SCRIPT)]
        wrapped = f"<semantics><mstyle><mrow>{SCRIPT}</mrow></mstyle><annotation>ignored</annotation></semantics>"
        self.assertEqual(self.result(MATH.format("", wrapped), expected)["status"], "pass")
        for expression in (SCRIPT.replace("msub", "msup"),
                           "<msub><mn>2</mn><mi>x</mi></msub>",
                           '<mstyle mathvariant="bold">' + SCRIPT + '</mstyle>'):
            with self.subTest(expression=expression):
                self.assertEqual(self.result(MATH.format("", expression), expected)["status"], "fail")
        self.assertEqual(self.result(MATH.format('display="block"', SCRIPT), expected)["status"], "fail")

    def test_matrix_order_and_missing_or_extra_equations(self):
        expected = [source("one", SCRIPT), source("two", MATRIX)]
        first = MATH.format("", SCRIPT)
        second = MATH.format("", MATRIX)
        self.assertEqual(self.result(first + second, expected)["counts"]["pass"], 2)
        for body in (first, first + second + second, second + first,
                     first + second.replace(">1<", ">X<").replace(">2<", ">1<").replace(">X<", ">2<")):
            with self.subTest(body=body):
                self.assertEqual(self.result(body, expected)["status"], "fail")

    def test_rows_and_operator_grouping_are_significant(self):
        row = "<mtr><mtd><mi>{}</mi></mtd></mtr>"
        table = "<mtable>{}{}</mtable>"
        left, right = row.format("x"), row.format("y")
        expression = table.format(left, right)
        self.assertEqual(self.result(MATH.format("", expression),
                                     [source("one", expression)])["status"], "pass")
        self.assertEqual(self.result(MATH.format("", table.format(right, left)),
                                     [source("one", expression)])["status"], "fail")
        span = "<mi>x</mi><mo>+</mo><mi>y</mi>"
        grouped = "<mrow>" + span + "</mrow><mo>×</mo><mi>z</mi>"
        ungrouped = span + "<mo>×</mo><mi>z</mi>"
        self.assertEqual(self.result(MATH.format("", ungrouped),
                                     [source("one", grouped)])["status"], "fail")

    def test_order_of_explicit_anchors(self):
        expected = [source("one", SCRIPT), source("two", SCRIPT)]
        first = MATH.format('id="one"', SCRIPT)
        second = MATH.format('id="two"', SCRIPT)
        self.assertEqual(self.result(first + second, expected)["status"], "pass")
        self.assertEqual(self.result(second + first, expected)["counts"]["fail"], 2)

    def test_image_requires_asset_and_pin(self):
        image = '<img id="one" class="inline-math" src="formula.svg" alt="x"/>'
        expected = [source("one", graphics=[{"sha256": hashlib.sha256(IMAGE).hexdigest()}])]
        self.assertEqual(self.result(image, expected)["status"], "pass")
        self.assertEqual(self.result(image, expected, image=None)["status"], "fail")
        self.assertEqual(self.result(image, expected, image=IMAGE.replace(b">x<", b">y<"))["status"], "fail")
        self.assertEqual(self.result(image, [source("one")])["status"], "review")
        self.assertEqual(self.result(image.replace('id="one" class="inline-math" ', ''), expected)["status"], "review")

    def test_text_and_mixed_output_leave_coverage_uncertain(self):
        expected = [source("one", SCRIPT), source("two", MATRIX)]
        first = MATH.format("", SCRIPT)
        image = '<img data-kind="equation" src="formula.svg"/>'
        self.assertEqual(self.result("<p>x and y</p>", expected)["status"], "review")
        report = self.result(first + image, expected)
        self.assertEqual(report["status"], "review")
        self.assertTrue(any(row["epub"]["kind"] == "image" for row in report["extra_candidates"]))

    def test_provisional_labels_are_checked_without_confirming_visuals(self):
        formulas = [source(f"id-{n}", mode="display-math") for n in (1, 2)]
        for n, formula in enumerate(formulas, 1):
            formula["xml"] = f"<disp-formula><label>({n})</label></disp-formula>"
        images = [
            f'<img data-kind="equation" src="formula.svg" alt="Equation ({n}): x"/>'
            for n in (1, 2)
        ]
        report = self.result("".join(images), formulas)
        self.assertEqual(report["provisional_labels"], {"count": 2, "in_source_order": True})
        self.assertEqual(report["status"], "review")
        self.assertEqual([row["asset_status"] for row in report["formulas"]], ["pass", "pass"])
        report = self.result("".join(reversed(images)), formulas)
        self.assertFalse(report["provisional_labels"]["in_source_order"])
        self.assertEqual(report["status"], "review")
        report = self.result(images[0] * 2, formulas)
        self.assertEqual(report["provisional_labels"]["count"], 0)
        report = self.result(images[0], formulas, image=None)
        self.assertEqual(report["formulas"][0]["reason"], "referenced image asset is missing")
        formulas[1]["xml"] = formulas[0]["xml"]
        report = self.result(images[0], formulas)
        self.assertEqual(report["provisional_labels"]["count"], 0)

    def test_image_pixel_pin(self):
        class Decoded:
            size = (1, 1)

            def __enter__(self):
                return self

            def __exit__(self, *error):
                return False

            def convert(self, mode):
                self.mode = mode
                return self

            def tobytes(self):
                return bytes([0, 0, 0, 255])

        image = '<img id="one" class="inline-math" src="formula.svg"/>'
        pin = hashlib.sha256(b"1x1:RGBA\0" + bytes([0, 0, 0, 255])).hexdigest()
        module = SimpleNamespace(Image=SimpleNamespace(open=lambda stream: Decoded()))
        with patch.dict(sys.modules, {"PIL": module}):
            expected = [source("one", graphics=[{"pixel_sha256": pin}])]
            self.assertEqual(self.result(image, expected)["status"], "pass")
            expected[0]["graphics"][0]["pixel_sha256"] = "0" * 64
            self.assertEqual(self.result(image, expected)["status"], "fail")

    @unittest.skipUnless(find_spec("PIL"), "Pillow is required for the PNG pixel test")
    def test_real_png_pixel_pin(self):
        from PIL import Image

        def png_bytes(image, compression):
            with BytesIO() as data:
                image.save(data, format="PNG", compress_level=compression)
                return data.getvalue()

        original = Image.new("RGBA", (7, 5), (255, 255, 255, 255))
        pin = hashlib.sha256(b"7x5:RGBA\0" + original.tobytes()).hexdigest()
        expression = '<img id="one" class="inline-math" src="formula.png"/>'
        expected = [source("one", graphics=[{"pixel_sha256": pin}])]
        low_compression = png_bytes(original, 0)
        high_compression = png_bytes(original, 9)
        self.assertNotEqual(low_compression, high_compression)
        for data in (low_compression, high_compression):
            self.assertEqual(self.result(expression, expected, data, png=True)["status"], "pass")

        original.putpixel((3, 2), (0, 0, 0, 255))
        changed = png_bytes(original, 9)
        self.assertEqual(self.result(expression, expected, changed, png=True)["status"], "fail")

    def test_formula_group(self):
        group = source("group", mode="display-math-group")
        formula = source("one", SCRIPT)
        formula["context"] = [{"type": group["type"], "source": group["source"]}]
        math = MATH.format('id="one"', SCRIPT)
        expected = [group, formula]
        self.assertEqual(self.result(f'<div id="group">{math}</div>', expected)["status"], "pass")
        self.assertEqual(self.result(f'<div id="group"/>{math}', expected)["status"], "fail")
        self.assertEqual(self.result(math, expected)["status"], "review")
