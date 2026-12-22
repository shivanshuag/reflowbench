"""Project an effective ReflowBench graph into DocLang 0.12 XML."""

from collections import Counter, defaultdict
from decimal import Decimal
from heapq import heapify, heappop, heappush
import re
from xml.etree import ElementTree as ET

from .inline_math import MATHML


NAMESPACE = "https://www.doclang.ai/ns/v0"
VERSION = "0.12"
LANGUAGES = {"ar": "ara", "de": "deu", "en": "eng", "fr": "fra"}
CELL_TAGS = {
    "column-header": "ched", "row-header": "rhed", "corner": "corn",
    "section-header": "srow", "cell": "fcel",
}
NODE_TAGS = {
    "title": "heading", "heading": "heading", "note": "footnote",
    "noteref": "marker", "figure": "picture", "table": "table",
    "inline-math": "formula", "display-math": "formula",
}
TEX_CHARS = {
    "{": r"\{", "}": r"\}", "%": r"\%", "&": r"\&", "#": r"\#",
    "_": r"\_", "$": r"\$", "\\": r"\backslash{}", "~": r"\sim ",
    "×": r"\times ", "−": "-", "…": r"\ldots ", "∑": r"\sum ",
    "∈": r"\in ", "∅": r"\varnothing ", "→": r"\to ", "∂": r"\partial ",
    "≤": r"\leq ", "∞": r"\infty ", "ψ": r"\psi ", "ϑ": r"\vartheta ",
    "β": r"\beta ", "ρ": r"\rho ", "\u00a0": r"\,",
}
TEX_VARIANTS = {"normal": "mathrm", "script": "mathcal", "double-struck": "mathbb",
                "bold": "mathbf", "bold-italic": "boldsymbol", "italic": "mathit"}
TEX_SPACES = {"negativethinmathspace": r"\!", "thinmathspace": r"\,", "0.167em": r"\,"}


def _latex(node, variant=None):
    """Render the Presentation MathML subset used by the reviewed equations."""
    if not node.tag.startswith(MATHML):
        raise ValueError(f"Unexpected MathML namespace in {node.tag}")
    tag = node.tag.removeprefix(MATHML)
    variant = node.get("mathvariant", variant)
    if tag in {"mi", "mn", "mo", "mtext"} and not len(node):
        raw = node.text or ""
        value = "".join(TEX_CHARS.get(char, char) for char in raw)
        if variant and any(char.isalnum() for char in raw):
            return "\\" + TEX_VARIANTS[variant] + "{" + value + "}"
        if tag == "mtext" and raw.strip() and not raw.isdecimal():
            return r"\text{" + value + "}"
        return value
    if tag == "mspace" and not len(node):
        width = node.get("width", "0em")
        if width in TEX_SPACES:
            return TEX_SPACES[width]
        if re.fullmatch(r"-?(?:\d+(?:\.\d+)?|\.\d+)(?:em|ex|pt)", width):
            return r"\hspace{" + width + "}"
        raise ValueError(f"Unsupported MathML spacing {width}")
    if tag == "semantics" and len(node):
        return _latex(node[0], variant)
    if (node.text or "").strip() or any((child.tail or "").strip() for child in node):
        raise ValueError(f"Unexpected MathML text in {tag}")
    parts = [_latex(child, variant) for child in node]
    if tag in {"math", "mrow", "mstyle", "mtd"}:
        return "".join(parts)
    if tag == "mfrac":
        numerator, denominator = parts
        return rf"\frac{{{numerator}}}{{{denominator}}}"
    if tag == "msub":
        base, subscript = parts
        return f"{{{base}}}_{{{subscript}}}"
    if tag == "msup":
        base, superscript = parts
        return f"{{{base}}}^{{{superscript}}}"
    if tag == "msubsup":
        base, subscript, superscript = parts
        return f"{{{base}}}_{{{subscript}}}^{{{superscript}}}"
    if tag == "mover":
        base, above = parts
        return rf"\overset{{{above}}}{{{base}}}"
    if tag == "msqrt":
        return r"\sqrt{" + "".join(parts) + "}"
    if tag == "mroot":
        base, degree = parts
        return rf"\sqrt[{degree}]{{{base}}}"
    if tag == "mtr":
        return " & ".join(parts)
    if tag == "mtable":
        alignments = {"left": "l", "center": "c", "right": "r"}
        columns = max(node, key=len, default=())
        alignment = "".join(alignments[cell.get("columnalign", "center")] for cell in columns)
        rows = r"\\ ".join(parts)
        if alignment and set(alignment) != {"c"}:
            return rf"\begin{{array}}{{{alignment}}}{rows}\end{{array}}"
        return rf"\begin{{matrix}}{rows}\end{{matrix}}"
    raise ValueError(f"Unsupported MathML element {tag}")


def _text(parent, value):
    if not value:
        return
    if re.search(r"[\t\n\r]| {2,}", value):
        ET.SubElement(parent, "content").text = value
    elif len(parent):
        parent[-1].tail = (parent[-1].tail or "") + value
    else:
        parent.text = (parent.text or "") + value


def _page_order(nodes, edges):
    """Respect same-page edges, with graph sequence as the tie breaker."""
    positions = {key: offset for offset, key in enumerate(nodes)}
    incoming = Counter()
    outgoing = defaultdict(list)
    for before, after in edges:
        if nodes[before]["page"] == nodes[after]["page"]:
            outgoing[before].append(after)
            incoming[after] += 1
    ready = [(nodes[key]["page"], positions[key], key) for key in nodes if not incoming[key]]
    heapify(ready)
    pages = defaultdict(list)
    count = 0
    while ready:
        page, _, key = heappop(ready)
        pages[page].append(key)
        count += 1
        for after in outgoing[key]:
            incoming[after] -= 1
            if not incoming[after]:
                heappush(ready, (page, positions[after], after))
    if count != len(nodes):
        raise ValueError("Effective graph contains a same-page reading order cycle")
    return pages


def _table_grid(rows, table_id):
    """Place cells into a grid while retaining their source row and cell indices."""
    grid = {}
    width = 0
    for row_index, row in enumerate(rows):
        col = 0
        for cell_index, cell in enumerate(row):
            while (row_index, col) in grid:
                col += 1
            rowspan, colspan = cell.get("rowspan", 1), cell.get("colspan", 1)
            if rowspan < 1 or colspan < 1 or row_index + rowspan > len(rows):
                raise ValueError(f"Invalid rowspan or colspan in {table_id}")
            for dy in range(rowspan):
                for dx in range(colspan):
                    pos = row_index + dy, col + dx
                    if pos in grid:
                        raise ValueError(f"Overlapping cells in {table_id}")
                    token = ("xcel" if dx and dy else "ucel" if dy else "lcel") if dx or dy else None
                    grid[pos] = (token, cell_index, cell)
            col += colspan
            width = max(width, col)
    return grid, width


def _thread_ids(nodes):
    roots = {}
    for key, node in nodes.items():
        if node["kind"] == "note" or node.get("continuation_of"):
            root = node
            seen = set()
            while root.get("continuation_of"):
                if root["id"] in seen:
                    raise ValueError(f"Continuation cycle at {root['id']}")
                seen.add(root["id"])
                root = nodes[root["continuation_of"]]
            roots[key] = root["id"]
            roots[root["id"]] = root["id"]
    ids = {root: str(i) for i, root in enumerate(dict.fromkeys(roots.values()), 1)}
    return {key: ids[root] for key, root in roots.items()}


class _Projection:
    def __init__(self, graph):
        self.graph = graph
        self.nodes = {node["id"]: node for node in graph["nodes"]}
        if len(self.nodes) != len(graph["nodes"]):
            raise ValueError("Effective graph contains duplicate node IDs")
        self.rendered = {}
        self.inline = defaultdict(list)
        self.captions = defaultdict(list)
        self.threads = _thread_ids(self.nodes)
        self.nested = set()
        for key, node in self.nodes.items():
            if node["kind"] == "inline-math" or (node["kind"] == "noteref" and "offset" in node):
                anchor = self.nodes[node["anchor"]]
                if node["page"] != anchor["page"]:
                    raise ValueError(f"Inline node {key} differs in page from its anchor")
                cell = node.get("cell")
                position = (cell["row"], cell["col"]) if cell is not None else None
                self.inline[(anchor["id"], position)].append(node)
                self.nested.add(key)
            for caption_id in node.get("captions", ()):
                if caption_id not in self.nested and self.nodes[caption_id]["page"] == node["page"]:
                    self.captions[key].append(self.nodes[caption_id])
                    self.nested.add(caption_id)

    def formula(self, element, node):
        try:
            payload = _latex(ET.fromstring(node["mathml"])).strip()
        except (ET.ParseError, KeyError, ValueError) as exc:
            raise ValueError(f"Cannot project MathML for {node['id']}: {exc}") from exc
        _text(element, payload)

    def mixed_text(self, element, node, value, cell=None):
        spans = []
        for inline in self.inline[(node["id"], cell)]:
            placement = inline.get("cell", inline)
            start = placement["offset"]
            end = placement["end"] if inline["kind"] == "inline-math" else start
            spans.append((start, end, inline, None))
        if cell is None:
            for link in node.get("links", ()):
                target_text = link["text"]
                if target_text and value.count(target_text) == 1:
                    start = value.index(target_text)
                    end = start + len(target_text)
                    if not any(start < right and left < end for left, right, *_ in spans):
                        spans.append((start, end, None, link["href"]))

        # The rtl formatting type contains raw text and formatting elements only.
        # Wrap each prose run when inline semantic children are also present.
        def add_text(text):
            if text and node.get("direction", self.graph.get("direction")) == "rtl":
                _text(ET.SubElement(element, "rtl"), text)
            else:
                _text(element, text)

        cursor = 0
        for start, end, inline, href in sorted(spans, key=lambda span: span[:2]):
            if not cursor <= start <= end <= len(value):
                raise ValueError(f"Invalid or overlapping inline spans in {node['id']}")
            add_text(value[cursor:start])
            if inline is not None:
                self.node(element, inline)
            else:
                link = ET.SubElement(element, "text")
                ET.SubElement(link, "href", uri=href)
                _text(link, value[start:end])
            cursor = end
        add_text(value[cursor:])

    def regular_table(self, element, node):
        rows = node["rows"]
        grid, width = _table_grid(rows, node["id"])
        for row in range(len(rows)):
            for col in range(width):
                slot = grid.get((row, col))
                if slot is None:
                    ET.SubElement(element, "ecel")
                    continue
                token, cell_index, cell = slot
                if token is None:
                    position = row, cell_index
                    inhabited = cell["text"] or self.inline[(node["id"], position)]
                    token = CELL_TAGS[cell.get("role", "cell")]
                    if token == "fcel" and not inhabited:
                        token = "ecel"
                    ET.SubElement(element, token)
                    if inhabited:
                        self.mixed_text(ET.SubElement(element, "text"), node, cell["text"], position)
                else:
                    ET.SubElement(element, token)
            ET.SubElement(element, "nl")

    def permission_table(self, element, node):
        ET.SubElement(element, "ecel")
        ET.SubElement(element, "ecel")
        for column in node["columns"]:
            ET.SubElement(element, "ched")
            _text(ET.SubElement(element, "text"), column)
        ET.SubElement(element, "ecel")
        ET.SubElement(element, "nl")
        for row in node["rows"]:
            for field in ("category", "license"):
                ET.SubElement(element, "rhed")
                _text(ET.SubElement(element, "text"), row[field])
            if len(row["permissions"]) != len(node["columns"]):
                raise ValueError(f"Permission column count mismatch in {node['id']}")
            for permission in row["permissions"]:
                ET.SubElement(element, "fcel")
                ET.SubElement(element, "checkbox", {"class": "selected" if permission else "unselected"})
            ET.SubElement(element, "fcel")
            _text(ET.SubElement(element, "text"), "\n".join(row["explanations"]))
            ET.SubElement(element, "nl")

    def node(self, parent, node, tag=None):
        key, kind = node["id"], node["kind"]
        tag = tag or NODE_TAGS.get(kind, "text")
        attributes = {"level": str(node["level"])} if kind == "heading" else {}
        if kind == "figure" and node.get("chart_type"):
            attributes["class"] = "chart"
        element = ET.SubElement(parent, tag, attributes)
        self.rendered[key] = element
        if key in self.threads:
            ET.SubElement(element, "thread", thread_id=self.threads[key])
        if kind == "noteref":
            ET.SubElement(element, "xref", thread_id=self.threads[node["target"]])
        for coordinate in node.get("bbox", ()):
            value, resolution = Decimal(str(coordinate)).as_integer_ratio()
            ET.SubElement(element, "location", value=str(value), resolution=str(resolution))
        for caption in self.captions[key]:
            self.node(element, caption, "caption")
        if kind in {"figure", "table"} and node.get("equivalent"):
            _text(ET.SubElement(element, "description"), node["equivalent"])
        if kind == "display-math" and node.get("label"):
            _text(ET.SubElement(element, "caption"), node["label"])

        if kind in {"inline-math", "display-math"}:
            self.formula(element, node)
        elif kind == "table" and "columns" in node:
            self.permission_table(element, node)
        elif kind == "table":
            self.regular_table(element, node)
        elif kind == "figure":
            if node["text"]:
                self.mixed_text(ET.SubElement(element, "text"), node, node["text"])
            for text in node.get("embedded_text", ()):
                _text(ET.SubElement(element, "text"), text)
        elif kind == "fact-list":
            listing = ET.SubElement(element, "list")
            for line in node["text"].splitlines():
                ET.SubElement(listing, "ldiv")
                _text(ET.SubElement(listing, "text"), line)
        else:
            if kind == "note" and node.get("label"):
                _text(ET.SubElement(element, "marker"), node["label"])
            self.mixed_text(element, node, node["text"])
        return element

    def project(self):
        root = ET.Element("doclang", xmlns=NAMESPACE, version=VERSION)
        head = ET.SubElement(root, "head")
        language = self.graph.get("language", "").split("-")[0].lower()
        if language in LANGUAGES:
            ET.SubElement(head, "language").text = LANGUAGES[language]
        if self.graph.get("pdf_sha256"):
            ET.SubElement(head, "document_hash", hash_function="sha256").text = self.graph["pdf_sha256"]
        pages = _page_order(self.nodes, self.graph["order"])
        for page in range(1, self.graph["pages"] + 1):
            if page > 1:
                ET.SubElement(root, "page_break")
            listing = None
            list_context = None
            for key in pages[page]:
                node = self.nodes[key]
                if node["kind"] == "exclude" or key in self.nested:
                    continue
                if node["kind"] == "list-item":
                    context = node.get("group"), node.get("section")
                    if listing is None or context != list_context:
                        listing = ET.SubElement(root, "list")
                        list_context = context
                    ET.SubElement(listing, "ldiv")
                    self.node(listing, node)
                else:
                    listing = None
                    if node["kind"] == "noteref":
                        # A marker is not allowed at document level.
                        self.node(ET.SubElement(root, "text"), node)
                    else:
                        self.node(root, node)
        missing = {key for key, node in self.nodes.items() if node["kind"] != "exclude"} - self.rendered.keys()
        if missing:
            raise ValueError(f"Missing DocLang locations for {', '.join(sorted(missing))}")

        paths = _element_paths(root)
        index = {key: paths[element] for key, element in self.rendered.items()}
        xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        return xml.replace(b"\r", b"&#13;") + b"\n", index


def _element_paths(root):
    paths = {}

    def visit(parent, prefix):
        counts = Counter()
        for child in parent:
            counts[child.tag] += 1
            path = f"{prefix}/{{{NAMESPACE}}}{child.tag}[{counts[child.tag]}]"
            paths[child] = path
            visit(child, path)

    visit(root, ".")
    return paths


def project_with_index(graph: dict) -> tuple[bytes, dict[str, str]]:
    """Return UTF-8 XML and root-relative ElementTree paths for projected graph IDs."""
    return _Projection(graph).project()


def project(graph: dict) -> bytes:
    """Return the DocLang XML projection of the effective graph."""
    return project_with_index(graph)[0]
