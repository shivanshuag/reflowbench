"""Helpers for local publisher-backed paper reference drafts."""

from xml.etree import ElementTree as ET


def local_name(element):
    return element.tag.rsplit("}", 1)[-1]


def linear_math(element):
    """Render the MathML subset using explicit grouping and script markers."""
    tag = local_name(element)
    children = [linear_math(child) for child in element]
    match tag:
        case "mi" | "mo" | "mn" | "mtext":
            return element.text or ""
        case "mspace":
            return " "
        case "math" | "mrow" | "mtd" | "mstyle":
            return "".join(children)
        case "msub":
            base, subscript = children
            return f"{base}_{{{subscript}}}"
        case "msup":
            base, superscript = children
            return f"{base}^{{{superscript}}}"
        case "msubsup":
            base, subscript, superscript = children
            return f"{base}_{{{subscript}}}^{{{superscript}}}"
        case "mfrac":
            numerator, denominator = children
            return f"({numerator})/({denominator})"
        case "mover":
            base, accent = children
            return f"over({base}, {accent})"
        case "mtr":
            return " | ".join(children)
        case "mtable":
            return "[ " + " ; ".join(children) + " ]"
        case _:
            raise ValueError(f"Unsupported MathML element {tag}")


def formula(element):
    """Select the semantic alternative once, omitting fallback graphics."""
    math = element.find("./{*}alternatives/{*}math")
    if math is None:
        math = element.find("./{*}math")
    if math is None:
        raise ValueError(f"Missing MathML for {element.get('id')}")
    return math, " ".join(linear_math(math).split())


def text(element):
    """Preserve mixed content and inline mathematics in JATS reading order."""
    if element is None:
        return ""

    def mixed(node):
        tag = local_name(node)
        if tag == "inline-formula":
            return formula(node)[1]
        content = (node.text or "") + "".join(
            mixed(child) + (child.tail or "") for child in node
        )
        if tag in {"sub", "sup"}:
            marker = "_" if tag == "sub" else "^"
            return f"{marker}{{{content}}}"
        return content

    return " ".join(mixed(element).split())


def indexed_paths(root):
    """Index JATS elements with local-name and same-name sibling positions."""
    paths = {}

    def visit(element, path):
        paths[element] = path
        positions = {}
        for child in element:
            tag = local_name(child)
            positions[tag] = positions.get(tag, 0) + 1
            visit(child, f"{path}/{tag}[{positions[tag]}]")

    visit(root, f"/{local_name(root)}")
    return paths


def math_xml(element):
    """Return the namespaced semantic markup without surrounding JATS text."""
    math, _ = formula(element)
    return ET.tostring(math, encoding="unicode").strip()
