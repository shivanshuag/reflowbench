"""Inventory review-required mathematical source evidence from pinned JATS bodies."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from .source_draft import XLINK, _extract_body, _local_name, _xml_article


MATHML = "{http://www.w3.org/1998/Math/MathML}"
MATH_TYPES = {"inline-math", "display-math", "display-math-group"}
GRAPHICS = {"graphic", "inline-graphic", "media"}
PRESENTATION_TAGS = {MATHML + tag for tag in """
    math mfrac mi mn mo mover mroot mrow mspace msqrt mstyle msub msubsup
    msup mtable mtd mtext mtr munder munderover
""".split()}


def _markup(element):
    """Represent the parsed tree including expanded names and ordered mixed content."""
    return {
        "tag": element.tag,
        "attributes": dict(sorted(element.attrib.items())),
        "text": element.text,
        "children": [
            {"element": _markup(child), "tail": child.tail} for child in element
        ],
    }


def _representations(formula):
    for child in formula:
        tag = _local_name(child)
        if tag == "alternatives":
            yield from _representations(child)
        elif tag not in {"label", "inline-formula", "disp-formula", "disp-formula-group"}:
            yield child


def _formula_evidence(obligation, by_path):
    formula = ET.fromstring(obligation["xml"])
    representations = list(_representations(formula))
    math = []
    graphics = []
    unsupported = []
    for element in representations:
        if element.tag == MATHML + "math":
            markup = _markup(element)
            math.append({
                "markup": markup,
                "markup_sha256": sha256(json.dumps(
                    markup, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                ).encode("utf-8")).hexdigest(),
                "element_counts": dict(Counter(node.tag for node in element.iter())),
                "layout_grid_row_cell_counts": [
                    [len(row.findall(MATHML + "mtd")) for row in table.findall(MATHML + "mtr")]
                    for table in element.iter(MATHML + "mtable")
                ],
            })
            unsupported.extend(
                node.tag for node in element.iter()
                if node.tag not in PRESENTATION_TAGS
            )
        elif _local_name(element) in GRAPHICS:
            graphics.append({"tag": element.tag, "href": element.get(XLINK)})
        else:
            unsupported.append(element.tag)
    mixed_content = any(
        (node.text or "").strip() or any((child.tail or "").strip() for child in node)
        for node in formula.iter()
        if node is formula or _local_name(node) == "alternatives"
    )
    flags = []
    if len(representations) > 1:
        flags.append("alternate-representations")
    if not math and graphics and len(graphics) == len(representations) and not mixed_content:
        flags.append("graphic-only")
    elif not math and obligation["type"] != "display-math-group":
        flags.append("no-mathml")
    if unsupported or mixed_content:
        flags.append("unsupported-markup")
    if any(not (graphic["href"] or "").strip() for graphic in graphics):
        flags.append("missing-graphic-reference")

    context = []
    parent_path = obligation["parent_obligation"]
    while parent_path is not None:
        parent = by_path[parent_path]
        context.append({"type": parent["type"], "source": parent["source"]})
        parent_path = parent["parent_obligation"]

    return {
        "source": obligation["source"],
        "type": obligation["type"],
        "context": list(reversed(context)),
        "representations": [element.tag for element in representations],
        "mathml": math,
        "graphics": graphics,
        "unsupported_tags": sorted(set(unsupported)),
        "flags": flags,
        "xml": obligation["xml"],
        "status": "review-required",
    }


def build_evidence(source: bytes, pilot: dict) -> tuple[dict, dict]:
    """Validate the source against one pilot row and return local evidence and counts."""
    digest = sha256(source).hexdigest()
    if digest != pilot["jats_sha256"]:
        raise ValueError("JATS SHA-256 mismatch")
    root, doi = _xml_article(source)
    if doi != pilot["doi"]:
        raise ValueError("JATS article DOI differs from pilot DOI")
    bodies = root.findall("./{*}body")
    if len(bodies) != 1 or len(bodies[0]) == 0:
        raise ValueError("expected one nonempty JATS article body")
    _, obligations = _extract_body(bodies[0])
    counts = Counter(row["type"] for row in obligations)
    by_path = {row["source"]["path"]: row for row in obligations}
    formulas = [
        _formula_evidence(row, by_path) for row in obligations if row["type"] in MATH_TYPES
    ]
    nested = sum(bool(row["context"]) for row in formulas)
    if counts != pilot["obligations"] or nested != pilot["nested_math_obligations"]:
        raise ValueError("source evidence counts differ from pilot inventory")
    summary = {
        "candidate_id": pilot["candidate_id"],
        "obligations": dict(counts),
        "nested_math_obligations": nested,
        "mathml_obligations": sum(bool(row["mathml"]) for row in formulas),
        "graphic_reference_obligations": sum(
            any((graphic["href"] or "").strip() for graphic in row["graphics"])
            for row in formulas
        ),
        "fractions": sum(rep["element_counts"].get(MATHML + "mfrac", 0)
                         for row in formulas for rep in row["mathml"]),
        "mathml_tables": sum(len(rep["layout_grid_row_cell_counts"])
                             for row in formulas for rep in row["mathml"]),
        "formula_flags": dict(Counter(flag for row in formulas for flag in row["flags"])),
        "status": "unreviewed",
    }
    return {
        "format_version": 1,
        "status": "unreviewed",
        "candidate_id": pilot["candidate_id"],
        "jats_sha256": digest,
        "formulas": formulas,
    }, summary


def _write_json(path, data):
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot", type=Path)
    parser.add_argument("xml_dir", type=Path)
    parser.add_argument("local_dir", type=Path)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        pilot = json.loads(args.pilot.read_text(encoding="utf-8"))
        results = [
            build_evidence((args.xml_dir / (row["candidate_id"] + ".xml")).read_bytes(), row)
            for row in pilot["drafts"]
        ]
        args.local_dir.mkdir(parents=True, exist_ok=True)
        for evidence, _ in results:
            _write_json(args.local_dir / (evidence["candidate_id"] + ".json"), evidence)
        _write_json(args.summary, {"format_version": 1, "articles": [row for _, row in results]})
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
