from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from reflowbench.doclang_xml import NAMESPACE, project, project_with_index


def _node(key, kind, text="", page=1, **fields):
    return {"id": key, "kind": kind, "page": page, "text": text,
            "bbox": [0.125, 0.25, 0.75, 1], **fields}


def _math(key, anchor, snippet, offset, end, **fields):
    return _node(key, "inline-math", snippet, anchor=anchor, offset=offset, end=end,
                 mathml='<math xmlns="http://www.w3.org/1998/Math/MathML">'
                        '<msub><mi>x</mi><mn>2</mn></msub></math>', **fields)


def _graph():
    return {
        "id": "example",
        "language": "en-AU",
        "pages": 3,
        "order": [["title", "para"], ["item-a", "item-b"], ["continued", "title"]],
        "nodes": [
            _node("para", "paragraph", "Take x2, then x2.\nSee the notes.",
                  links=[{"text": "notes", "href": "https://example.org/notes"}]),
            _node("title", "heading", "Example & scope", level=2),
            _node("item-b", "list-item", "Second", group="list"),
            _node("item-a", "list-item", "First", group="list"),
            _node("caption", "caption", "Figure shows x2."),
            _node("figure", "figure", captions=["caption"], equivalent="Observed plot."),
            _node("table", "table", rows=[
                [{"role": "corner", "text": "Span", "rowspan": 2, "colspan": 2},
                 {"role": "column-header", "text": "Value"}],
                [{"role": "cell", "text": "x2 and x2"}],
            ]),
            _node("continued", "paragraph", "Continued.", page=3, continuation_of="para"),
            _node("footnote", "note", "A note.", label="1"),
            _node("reference", "noteref", "1", anchor="para", offset=17, target="footnote"),
            _node("excluded", "exclude", "Page number"),
            _math("formula", "para", "x_{2}", 14, 16),
            _math("caption-formula", "caption", "x_{2}", 13, 15),
            _math("table-formula", "table", "x_{2}", 7, 9,
                  cell={"row": 1, "col": 0, "offset": 0, "end": 2}),
            _node("display", "display-math", label="(1)",
                  mathml='<math xmlns="http://www.w3.org/1998/Math/MathML">'
                         '<mfrac><mi>x</mi><mn>2</mn></mfrac></math>'),
        ],
    }


def _parse(graph):
    xml, index = project_with_index(graph)
    assert xml == project(graph)
    root = ET.fromstring(xml)
    resolved = {key: root.find(path) for key, path in index.items()}
    assert all(node is not None for node in resolved.values())
    assert len(set(resolved.values())) == len(index)
    assert set(index) == {node["id"] for node in graph["nodes"] if node["kind"] != "exclude"}
    return root, resolved


class DocLangProjectionTests(unittest.TestCase):
    def test_physical_pages_order_and_structure(self):
        root, nodes = _parse(_graph())
        assert root.tag == f"{{{NAMESPACE}}}doclang"
        assert root.get("version") == "0.12"
        assert root.findtext("./{*}head/{*}language") == "eng"
        assert nodes["title"].get("level") == "2"
        assert nodes["title"][-1].tail == "Example & scope"
        assert [(e.get("value"), e.get("resolution")) for e in nodes["title"].findall("{*}location")] == [
            ("1", "8"), ("1", "4"), ("3", "4"), ("1", "1"),
        ]
        assert list(root).index(nodes["title"]) < list(root).index(nodes["para"])
        assert list(root)[-3:-1] == root.findall("{*}page_break")
        assert root[-1] is nodes["continued"]
        assert nodes["para"].find("{*}thread").attrib == nodes["continued"].find("{*}thread").attrib
        listing = root.find("{*}list")
        assert list(listing)[1::2] == [nodes["item-a"], nodes["item-b"]]
        assert len(listing.findall("{*}ldiv")) == 2
        assert nodes["figure"].find("{*}caption") is nodes["caption"]
        assert nodes["figure"].findtext("{*}description") == "Observed plot."
        assert nodes["figure"].find("{*}src") is None


    def test_native_math_and_note_spliced_at_graph_offsets(self):
        _, nodes = _parse(_graph())
        paragraph = nodes["para"]
        inline = nodes["formula"]
        assert paragraph.find("{*}formula") is inline
        assert paragraph.find("{*}location[4]").tail == "Take x2, then "
        assert inline[-1].tail == r"{x}_{2}"
        assert inline.tail == "."
        reference = nodes["reference"]
        assert paragraph.find("{*}marker") is reference
        assert reference.find("{*}xref").attrib == nodes["footnote"].find("{*}thread").attrib
        assert reference[-1].tail == "1"
        assert paragraph.findtext("{*}content") == "\nSee the "
        assert paragraph.find("./{*}text/{*}href").get("uri") == "https://example.org/notes"
        assert nodes["caption"].find("{*}formula") is nodes["caption-formula"]
        assert nodes["display"].findtext("{*}caption") == "(1)"
        assert nodes["display"][-1].tail == r"\frac{x}{2}"


    def test_otsl_spans_and_raw_cell_coordinates(self):
        _, nodes = _parse(_graph())
        table = nodes["table"]
        tags = [e.tag.removeprefix(f"{{{NAMESPACE}}}") for e in table][4:]
        assert tags == ["corn", "text", "lcel", "ched", "text", "nl", "ucel",
                        "xcel", "fcel", "text", "nl"]
        assert table[-2].find("{*}formula") is nodes["table-formula"]
        assert nodes["table-formula"].tail == " and x2"


    def test_permission_table_and_rtl(self):
        graph = {"pages": 1, "nodes": [
            _node("matrix", "table", columns=["Copied", "Changed"], rows=[{
                "category": "Public", "license": "Example", "permissions": [True, False],
                "explanations": ["Copy permitted", "Changes restricted"],
            }]),
            _node("right-to-left", "paragraph", "قراءة", direction="rtl"),
            _node("facts", "fact-list", "A: one\nB: two"),
        ], "order": []}
        _, nodes = _parse(graph)
        assert [e.get("class") for e in nodes["matrix"].findall("{*}checkbox")] == ["selected", "unselected"]
        assert nodes["right-to-left"].findtext("{*}rtl") == "قراءة"
        assert len(nodes["facts"].findall("./{*}list/{*}ldiv")) == 2


    def test_overlapping_inline_spans_are_rejected(self):
        graph = _graph()
        graph["nodes"].append(_math("overlap", "para", "x_{2}", 15, 17))
        with self.assertRaisesRegex(ValueError, "overlapping inline spans"):
            project(graph)


    def test_duplicate_node_ids_are_rejected(self):
        graph = _graph()
        graph["nodes"].append(graph["nodes"][0])
        with self.assertRaisesRegex(ValueError, "duplicate node IDs"):
            project(graph)

    def test_continuation_cycles_are_rejected(self):
        graph = _graph()
        graph["nodes"][0]["continuation_of"] = "continued"
        with self.assertRaisesRegex(ValueError, "Continuation cycle"):
            project(graph)

    @unittest.skipUnless(find_spec("doclang") and find_spec("saxonche"),
                         "optional DocLang and Saxon toolkit")
    def test_upstream_schema_and_schematron(self):
        import doclang

        with TemporaryDirectory() as directory:
            path = Path(directory) / "example.xml"
            path.write_bytes(project(_graph()))
            doclang.validate(path, strict_declared_version=True)
