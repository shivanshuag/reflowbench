import unittest
from io import BytesIO
from zipfile import ZipFile

from reflowbench.content_alignment import align
from reflowbench.editorial import digest
from reflowbench.raster_text import evaluate, review_side

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c02"
    "0000000b4944415478da6364f80f00010501012718e3660000000049454e44ae426082"
)


def ebook():
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("META-INF/container.xml", '<container><rootfile full-path="book.opf"/></container>')
        archive.writestr("book.opf", """
          <package><manifest>
          <item id="main" href="text/body.xhtml"/>
          <item id="nav" href="nav.xhtml" properties="nav"/>
          </manifest><spine><itemref idref="main"/><itemref idref="nav"/></spine></package>
        """)
        archive.writestr("text/body.xhtml", """
          <html><body>Selectable text here<img src="../images/card.png" alt=""/>
          <div hidden=""><img src="../images/hidden.png"/></div></body></html>
        """)
        archive.writestr("nav.xhtml", '<html><body><img src="images/nav.png"/></body></html>')
        for name in ("card", "hidden", "nav", "unused"):
            archive.writestr(f"images/{name}.png", PNG)
    return stream.getvalue()


class RasterTests(unittest.TestCase):
    def setUp(self):
        self.epub = ebook()
        self.units = [
            {"id": "selectable", "text": "Selectable text here"},
            {"id": "full", "text": "Fully depicted text"},
            {"id": "partial", "text": "Blurred smaller lettering"},
        ]
        output = self.units[0]["text"]
        self.side = {"output": output, "alignment": align(self.units, output), "refused": False}
        self.row = {"id": "full", "image": "images/card.png", "image_sha256": digest(PNG), "status": "full"}
        self.review = {"epub_sha256": digest(self.epub), "units": [self.row]}

    def score(self):
        return review_side(self.epub, self.units, self.side, self.review)

    def test_distinguishes_full_partial_and_selectable(self):
        self.review["units"].append({**self.row, "id": "partial", "status": "partial"})
        self.assertEqual(self.score(), {
            "alignment_units": 3,
            "selectable_matched_units": 1,
            "alignment_unresolved_units": 2,
            "reviewed_raster_full_units": 1,
            "reviewed_raster_partial_units": 1,
            "unreviewed_unresolved_units": 0,
        })

    def test_refuses_matched_unknown_and_duplicate_units(self):
        for identifier in ("selectable", "missing", "full"):
            with self.subTest(identifier=identifier):
                self.review["units"] = [self.row, {**self.row, "id": identifier}]
                with self.assertRaisesRegex(ValueError, "unique unresolved"):
                    self.score()

    def test_refuses_unreferenced_hidden_and_navigation_images(self):
        for name in ("unused", "hidden", "nav", "missing"):
            with self.subTest(name=name):
                self.row["image"] = f"images/{name}.png"
                with self.assertRaisesRegex(ValueError, "absent from EPUB spine"):
                    self.score()

    def test_refuses_modified_image_or_epub_hash(self):
        self.row["image_sha256"] = digest(b"different image")
        with self.assertRaisesRegex(ValueError, "SHA-256 differs"):
            self.score()
        self.review["epub_sha256"] = digest(b"different EPUB")
        with self.assertRaisesRegex(ValueError, "EPUB SHA-256 mismatch"):
            self.score()

    def test_refuses_changed_review_input_hash(self):
        inputs = {name: name.encode() for name in ("alignment", "plan", "reference", "pdf")}
        review = {"version": 1, **{f"{name}_sha256": digest(data) for name, data in inputs.items()}}
        for name in inputs:
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, f"{name} SHA-256 mismatch"):
                    evaluate(review, **{**inputs, name: b"changed"}, epubs={})

    def test_refuses_inconsistent_alignment(self):
        self.side["output"] = "Fully depicted text"
        with self.assertRaisesRegex(ValueError, "recomputed alignment"):
            self.score()
