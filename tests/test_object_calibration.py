from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from reflowbench.object_calibration import _cell_key, score


def make_epub(path, body, images=None):
    with ZipFile(path, "w") as archive:
        archive.writestr("META-INF/container.xml",
                         '<container><rootfiles><rootfile full-path="book.opf"/></rootfiles></container>')
        archive.writestr("book.opf", '<package><manifest><item id="chapter" href="c.xhtml" '
                         'media-type="application/xhtml+xml"/></manifest><spine><itemref idref="chapter"/>'
                         '</spine></package>')
        archive.writestr("c.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
                         + body + '</body></html>')
        for name, image in (images or {}).items():
            archive.writestr(name, image)
    return path


def table_graph():
    return {"nodes": [
        {"id": "table", "kind": "table", "captions": ["caption"], "rows": [
            [{"text": "", "role": "column-header"}, {"text": "North", "role": "column-header"},
             {"text": "South", "role": "column-header"}],
            [{"text": "Rain", "role": "row-header"}, {"text": "−1.25×10−3", "role": "cell"},
             {"text": "12", "role": "cell"}],
        ]},
        {"id": "caption", "kind": "caption", "text": "Readings by station"},
    ]}


class ObjectCalibrationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "sample.epub"

    def dimensions(self, body, graph, kind):
        return score(make_epub(self.path, body), graph)[kind]["dimensions"]

    def test_correct_scopes_and_explicit_headers(self):
        for attributes in ('', ' headers="row north"'):
            with self.subTest(attributes=attributes):
                body = f"""
                    <table aria-labelledby="label"><thead><tr><th/><th id="north" scope="col">North</th>
                    <th scope="col">South</th></tr></thead><tbody><tr>
                    <th id="row" scope="row">Rain</th><td{attributes}>-0.00125</td><td>12</td>
                    </tr></tbody></table><p id="label">Readings by station</p>
                """
                dimensions = self.dimensions(body, table_graph(), "tables")
                for axis in dimensions:
                    self.assertEqual(dimensions[axis]["pass"], 1, axis)

    def test_swapped_values_and_wrong_header_ids(self):
        template = """
            <table><caption>Readings by station</caption><tr><th/><th id="north">North</th>
            <th id="south">South</th></tr><tr><th id="row">Rain</th>
            <td headers="row {header}">{first}</td><td>{second}</td></tr></table>
        """
        for case, relationship_pass in (
            (dict(header="north", first=12, second="-1.25e-3"), 0),
            (dict(header="south", first="-1.25e-3", second=12), 1),
            (dict(header="missing", first="-1.25e-3", second=12), 1),
        ):
            with self.subTest(case=case):
                dimensions = self.dimensions(template.format(**case), table_graph(), "tables")
                self.assertEqual(dimensions["cell_content"]["pass"], 1)
                self.assertEqual(dimensions["relationships"]["pass"], relationship_pass)
                self.assertEqual(dimensions["header_associations"]["fail"], 1)

    def test_normalization_preserves_meaningful_spaces_and_superscripts(self):
        self.assertNotEqual(_cell_key("1 2"), _cell_key("12"))
        self.assertNotEqual(_cell_key("no change"), _cell_key("nochange"))
        self.assertNotEqual(_cell_key("x²"), _cell_key("x2"))
        self.assertEqual(_cell_key("−1.25 × 10⁻³"), _cell_key("-0.00125"))

    def test_classless_row_cards_keep_values_but_lose_a_column_label(self):
        body = """
            <figure><figcaption>Readings by station</figcaption><div>
                 <div><p><b><span>North:</span></b> <b>Rain · -0.00125</b></p>
                      <p><b>South:</b> 12</p></div>
            </div></figure>
        """
        for drop_label in (False, True):
            with self.subTest(drop_label=drop_label):
                actual = body.replace('<b><span>North:</span></b>', '') if drop_label else body
                result = score(make_epub(self.path, actual), table_graph())["tables"]
                self.assertEqual(result["card_candidates"], 1)
                self.assertEqual(result["card_values"]["positioned_values"], 3)
                self.assertEqual(result["dimensions"]["relationships"]["pass"], int(not drop_label))

    def test_figure_caption_binding_requires_an_identified_object(self):
        graph = {"nodes": [
            {"id": "one", "kind": "figure", "captions": ["c1"], "equivalent": "Light arcs over trees"},
            {"id": "two", "kind": "figure", "captions": ["c2"], "equivalent": "Snow on red hills"},
            {"id": "c1", "kind": "caption", "text": "First scene"},
            {"id": "c2", "kind": "caption", "text": "Second scene"},
        ]}
        one = '<img src="one.png" alt="Light arcs over trees"/>'
        two = '<img src="two.png" alt="Snow on red hills"/>'
        for body, passed in [
            (f'<figure>{one}<figcaption>First scene</figcaption></figure>'
             f'<figure>{two}<figcaption>Second scene</figcaption></figure>', 2),
            (f'<figure>{one}<figcaption>Second scene</figcaption></figure>'
             f'<figure>{two}<figcaption>First scene</figcaption></figure>', 0),
            (f'<figure>{one}</figure><p>Intervening prose</p><p>First scene</p>'
             f'<figure>{two}<figcaption>Second scene</figcaption></figure>', 1),
            (f'<figure aria-labelledby="first">{one}</figure><p>Intervening prose</p>'
             f'<p id="first">First scene</p><figure>{two}<figcaption>Second scene</figcaption></figure>', 2),
        ]:
            with self.subTest(body=body):
                dimensions = self.dimensions(body, graph, "figures")
                self.assertEqual(dimensions["caption_text"]["pass"], 2)
                self.assertEqual(dimensions["accessible_equivalent"]["pass"], 2)
                self.assertEqual(dimensions["association"]["pass"], passed)
                self.assertEqual(dimensions["association"]["fail"], 2 - passed)

        repeated_alt = ('<figure><img src="swapped.png" alt="First scene"/>'
                        '<figcaption>First scene</figcaption></figure>')
        dimensions = self.dimensions(repeated_alt, graph, "figures")
        self.assertEqual(dimensions["caption_markup_binding"]["pass"], 1)
        self.assertEqual(dimensions["association"]["pass"], 0)
        self.assertEqual(dimensions["accessible_equivalent"]["fail"], 1)
