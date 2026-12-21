"""Compare EPUB equations with pinned, review-required source evidence."""

import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from .epub import _target
from .math_evidence import MATHML, PRESENTATION_TAGS, _markup


XHTML = "{http://www.w3.org/1999/xhtml}"
TOKENS = {"mi", "mn", "mo", "mtext"}
ARITY = {"mfrac": 2, "mroot": 2, "msub": 2, "msup": 2, "msubsup": 3,
         "mover": 2, "munder": 2, "munderover": 3}
ROW_CONTAINERS = {"math", "mtd", "msqrt", "mstyle"}
IGNORED_ATTRIBUTES = {"id", "{http://www.w3.org/XML/1998/namespace}id",
                      "data-source-path"}
FORMULA_MARKERS = {"equation", "formula", "inline-formula", "disp-formula",
                   "display-math", "inline-math", "math"}
INLINE_MARKERS = {"inline-formula", "inline-math", "math-inline"}
BLOCK_MARKERS = {"disp-formula", "display-math", "math-display"}
GROUP_MARKERS = {"disp-formula-group", "display-math-group"}


class Unsupported(ValueError):
    """The structural comparison cannot interpret this representation."""


def _canonical(node, root=False):
    tag = node["tag"]
    name = tag.removeprefix(MATHML)
    attrs = {key: value for key, value in node["attributes"].items()
             if key not in IGNORED_ATTRIBUTES}
    if root:
        attrs.pop("display", None)
    if "style" in attrs or "class" in attrs or "href" in attrs:
        raise Unsupported("MathML styling or references require review")
    children = node["children"]
    body = node["text"] or ""
    if any((child["tail"] or "").strip() for child in children):
        raise Unsupported("mixed MathML content")
    if tag == MATHML + "semantics" and not attrs and children and not body.strip():
        if all(child["element"]["tag"] in {MATHML + "annotation", MATHML + "annotation-xml"}
               for child in children[1:]):
            return _canonical(children[0]["element"])
    if tag not in PRESENTATION_TAGS or (name == "math" and not root):
        raise Unsupported("unsupported MathML element")
    if name in TOKENS:
        if children:
            raise Unsupported("mixed MathML token content")
        return name, tuple(sorted(attrs.items())), body.strip(" \t\r\n")
    if body.strip() or (name in ARITY and len(children) != ARITY[name]):
        raise Unsupported("unexpected MathML content or arity")
    values = tuple(_canonical(child["element"]) for child in children)
    if name in {"mrow", "mstyle"} and not attrs:
        if len(values) == 1:
            return values[0]
        name = "mrow"
    if name in ROW_CONTAINERS and len(values) == 1 and values[0][:2] == ("mrow", ()):
        values = values[0][2]
    return name, tuple(sorted(attrs.items())), values


def _markers(node):
    return set(node.get("class", "").split()) | set(node.get("role", "").split()) | set(node.get("data-kind", "").split())


def _mode(node, ancestors):
    explicit = node.get("display")
    if explicit is not None:
        return {"block": "display-math", "inline": "inline-math"}.get(explicit)
    for container in (node, *reversed(ancestors)):
        markers = _markers(container)
        if markers & INLINE_MARKERS:
            return "inline-math"
        if markers & BLOCK_MARKERS:
            return "display-math"
    if node.tag == MATHML + "math":
        return "inline-math"
    return None


def _inventory(archive, formulas):
    by_id = Counter(formula["source"].get("id") for formula in formulas)
    paths = {formula["source"]["path"] for formula in formulas}
    groups = {formula["source"]["path"] for formula in formulas
              if formula["type"] == "display-math-group"}
    ids = {formula["source"]["id"]: formula["source"]["path"]
           for formula in formulas if by_id[formula["source"].get("id")] == 1
           and formula["source"].get("id")}
    opf = ET.fromstring(archive.read("META-INF/container.xml")).find(".//{*}rootfile").get("full-path")
    package = ET.fromstring(archive.read(opf))
    manifest = {node.get("id"): node for node in package.findall("./{*}manifest/{*}item")}
    items = {}
    for node in manifest.values():
        target = _target(opf, node.get("href"))
        if target:
            items[target[0]] = node.get("media-type", "")
    candidates, unlabelled, group_locations = [], [], {}

    def visit(node, ancestors):
        if (node.tag in {XHTML + tag for tag in ("head", "nav", "script", "template")}
                or "hidden" in node.attrib
                or re.search(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)",
                             node.get("style", ""), re.I)):
            return
        own = node.get("data-source-path") or ids.get(node.get("id"))
        chain = (own, *(parent.get("data-source-path") or ids.get(parent.get("id"))
                        for parent in reversed(ancestors)))
        path = next((key for key in chain if key and key not in groups), None)
        scope = [key for key in reversed(chain) if key in groups]
        if own in groups:
            group_locations.setdefault(own, []).append((chapter, node.get("id"), scope[:-1]))
        markers = set().union(*(_markers(parent) for parent in (*ancestors, node)))
        location = {"chapter": chapter, "id": node.get("id"), "source_path": path,
                    "group_paths": scope}
        if node.tag == MATHML + "math":
            candidates.append(dict(location, kind="mathml", mode=_mode(node, ancestors),
                                   markup=_markup(node)))
            return
        if node.tag == XHTML + "img":
            alt = node.get("alt", "")
            filename = Path((node.get("src") or "").split("?", 1)[0]).stem
            for label in (alt, filename):
                if path is None and label in ids and ids[label] not in groups:
                    path = ids[label]
            if path or markers & (FORMULA_MARKERS | GROUP_MARKERS | INLINE_MARKERS | BLOCK_MARKERS) or re.match(
                r"\s*(?:equation|formula|math)\b", alt, re.I
            ):
                candidates.append(dict(
                    location, source_path=path, kind="image", mode=_mode(node, ancestors), alt=alt,
                    reference=node.get("src"), adaptive=bool(node.get("srcset"))
                    or any(parent.tag == XHTML + "picture" for parent in ancestors),
                ))
            else:
                unlabelled.append(location)
            return
        before = len(candidates)
        for child in node:
            visit(child, (*ancestors, node))
        if len(candidates) == before and (own in paths - groups or _markers(node) &
                ((FORMULA_MARKERS | INLINE_MARKERS | BLOCK_MARKERS) - GROUP_MARKERS)):
            candidates.append(dict(location, kind="unsupported", mode=_mode(node, ancestors)))
        elif node.tag in {"{http://www.w3.org/2000/svg}svg", XHTML + "object", XHTML + "canvas"}:
            unlabelled.append(location)

    for ref in package.findall("./{*}spine/{*}itemref"):
        item = manifest[ref.get("idref")]
        if "nav" in item.get("properties", "").split():
            continue
        target = _target(opf, item.get("href"))
        if not target:
            raise ValueError("external EPUB spine item")
        chapter = target[0]
        body = ET.fromstring(archive.read(chapter)).find(XHTML + "body")
        if body is None:
            raise ValueError(f"missing XHTML body in {chapter}")
        visit(body, ())
    return candidates, unlabelled, group_locations, items


def _image(archive, manifest, candidate, formula, *, asset_only=False):
    if candidate["adaptive"]:
        return "review", "adaptive image source requires review"
    reference = candidate["reference"]
    try:
        target = _target(candidate["chapter"], reference) if reference else None
    except ValueError:
        target = None
    if not target or target[0] not in manifest or not manifest[target[0]].startswith("image/"):
        return "fail", "image reference does not identify a local manifest image"
    try:
        asset = archive.read(target[0])
    except KeyError:
        return "fail", "referenced image asset is missing"
    if not asset:
        return "fail", "referenced image asset is empty"
    if asset_only:
        return "pass", "reference resolves to a nonempty local manifest image"
    pins = [rep.get("sha256") for rep in formula["graphics"] if rep.get("sha256")]
    pixels = [rep.get("pixel_sha256") for rep in formula["graphics"] if rep.get("pixel_sha256")]
    if target[1]:
        return "review", "image fragment requires rendered comparison"
    if sha256(asset).hexdigest() in pins:
        return "pass", "matches pinned image bytes"
    if pixels:
        try:
            from PIL import Image
        except ImportError:
            return "review", "Pillow is required to compare pinned image pixels"
        try:
            with Image.open(BytesIO(asset)) as image:
                if getattr(image, "n_frames", 1) != 1:
                    return "review", "animated image requires rendered comparison"
                rgba = image.convert("RGBA")
                width, height = rgba.size
                digest = sha256(f"{width}x{height}:RGBA\0".encode() + rgba.tobytes()).hexdigest()
        except (OSError, ValueError, Image.DecompressionBombError):
            return "review", "image pixels could not be compared"
        if digest in pixels:
            return "pass", "matches pinned image pixels"
    if pins or pixels:
        return "fail", "image differs from the trusted pin"
    return "review", "no trusted image pin for this formula"


def _compare(archive, manifest, candidate, formula):
    if candidate["mode"] is not None and candidate["mode"] != formula["type"]:
        return "fail", "inline/display placement differs"
    if candidate["kind"] == "image":
        status, reason = _image(archive, manifest, candidate, formula)
    elif candidate["kind"] == "mathml" and formula["mathml"]:
        try:
            observed = _canonical(candidate["markup"], root=True)
        except Unsupported as error:
            return "review", str(error)
        unknown = False
        for rep in formula["mathml"]:
            try:
                if observed == _canonical(rep["markup"], root=True):
                    if "unsupported-markup" in formula.get("flags", ()):
                        return "review", "source has unsupported content alongside matching MathML"
                    status, reason = "pass", "matches source MathML structure"
                    break
            except Unsupported:
                unknown = True
        else:
            if unknown or "unsupported-markup" in formula.get("flags", ()):
                return "review", "source includes unsupported mathematical markup"
            return "fail", "MathML structure differs"
    else:
        return "review", "representations require visual or manual comparison"
    if status == "pass" and candidate["mode"] is None:
        return "review", "inline/display placement is undetermined"
    return status, reason


def _label_bindings(ordered, candidates, bound):
    """Link unique numbered display labels provisionally."""
    labels = {}
    for formula in ordered:
        if formula["type"] != "display-math" or not formula.get("xml"):
            continue
        label = ET.fromstring(formula["xml"]).find("./{*}label")
        if label is not None:
            value = "".join(label.itertext()).strip()
            if re.fullmatch(r"\(\d+[a-zA-Z]?\)", value):
                labels.setdefault(value, []).append(formula["source"]["path"])
    images = {}
    for index, candidate in enumerate(candidates):
        if candidate["kind"] != "image" or candidate["mode"] == "inline-math":
            continue
        label = re.match(r"\s*Equation\s+(\(\d+[a-zA-Z]?\))\s*:",
                         candidate["alt"], re.I)
        if label:
            images.setdefault(label[1], []).append(index)
    matches = {}
    for label, paths in labels.items():
        indices = images.get(label, [])
        if len(paths) == len(indices) == 1 and paths[0] not in bound:
            candidate = candidates[indices[0]]
            if candidate["source_path"] is None:
                matches[paths[0]] = (label, indices[0])
    return matches


def evaluate(epub_path, evidence_dict):
    """Return an evidence-bound diagnostic for the EPUB logical spine."""
    if evidence_dict.get("format_version") != 1:
        raise ValueError("expected version 1 math evidence")
    formulas = evidence_dict["formulas"]
    ordered = [formula for formula in formulas if formula["type"] != "display-math-group"]
    source_order = {formula["source"]["path"]: index for index, formula in enumerate(ordered)}
    if len({row["source"]["path"] for row in formulas}) != len(formulas):
        raise ValueError("math evidence paths must be unique")
    with ZipFile(epub_path) as archive:
        candidates, unlabelled, groups, manifest = _inventory(archive, formulas)
        bound = {}
        detail = {}
        extras = []
        for index, candidate in enumerate(candidates):
            path = candidate["source_path"]
            if path in source_order:
                bound.setdefault(path, []).append(index)
        has_anchors = bool(bound)
        provisional = _label_bindings(ordered, candidates, bound)
        label_order = [path for path, (_, index) in sorted(
            provisional.items(), key=lambda entry: entry[1][1]
        )]
        labels_in_order = label_order == sorted(label_order, key=source_order.__getitem__)
        pure = bool(candidates) and all(c["kind"] == "mathml" for c in candidates)
        if (not has_anchors and pure and all(c["source_path"] is None for c in candidates)
                and (not unlabelled or len(candidates) >= len(ordered))):
            for index, formula in enumerate(ordered[:len(candidates)]):
                bound[formula["source"]["path"]] = [index]
        matched = {index for indexes in bound.values() for index in indexes}
        matched.update(index for _, index in provisional.values())
        actual_order = [c["source_path"] for c in candidates
                        if c["source_path"] in source_order]
        displaced = {observed for observed, expected in zip(
            actual_order, sorted(actual_order, key=source_order.__getitem__)
        ) if observed != expected}
        for formula in formulas:
            source = formula["source"]
            path = source["path"]
            context = [parent["source"]["path"] for parent in formula["context"]
                       if parent["type"] == "display-math-group"]
            result = {"source": source, "type": formula["type"]}
            if formula["type"] == "display-math-group":
                locations = groups.get(path, [])
                if not locations:
                    status, reason = "review", "source formula group has no explicit EPUB binding"
                elif len(locations) != 1 or locations[0][2] != context:
                    status, reason = "fail", "formula group is duplicated or placed in the wrong group"
                else:
                    status, reason = "pass", "source formula group is explicitly bound"
            elif path in provisional:
                label, index = provisional[path]
                candidate = candidates[index]
                asset_status, asset_reason = _image(archive, manifest, candidate, {}, asset_only=True)
                status = "fail" if asset_status == "fail" else "review"
                reason = asset_reason if status == "fail" else "label suggests a correspondence"
                result.update(epub=candidate, binding="provisional-label", label=label,
                              asset_status=asset_status, asset_reason=asset_reason)
            else:
                indexes = bound.get(path, [])
                if not indexes:
                    if (pure and not unlabelled and len(matched) == len(candidates)
                            and all(row["mathml"] for row in ordered)):
                        status, reason = "fail", "formula missing from identifiable MathML sequence"
                    else:
                        status, reason = "review", "no unambiguous EPUB equation for source position"
                elif len(indexes) > 1:
                    status, reason = "review", "multiple representations at the formula position"
                    representations = [candidates[index] for index in indexes]
                    result["epub_representations"] = [
                        {key: value for key, value in candidate.items() if key != "markup"}
                        for candidate in representations
                    ]
                    if all(candidate["kind"] == "mathml" for candidate in representations):
                        status, reason = "fail", "multiple MathML equations at the formula position"
                    for candidate in representations:
                        if candidate["kind"] == "image":
                            asset_status, asset_reason = _image(archive, manifest, candidate, formula)
                            if asset_status == "fail":
                                status, reason = asset_status, asset_reason
                else:
                    candidate = candidates[indexes[0]]
                    result["epub"] = {key: value for key, value in candidate.items() if key != "markup"}
                    result["binding"] = "source-anchor" if has_anchors else "spine-order"
                    if path in displaced or (candidate["group_paths"] != context and
                                               all(key in groups for key in context)):
                        status, reason = "fail", "equation appears at the wrong source position"
                    else:
                        status, reason = _compare(archive, manifest, candidate, formula)
                        if status == "pass" and candidate["group_paths"] != context:
                            status, reason = "review", "formula group placement could not be verified"
            detail[path] = dict(result, status=status, reason=reason)
        for index, candidate in enumerate(candidates):
            if index not in matched:
                extra = (not ordered or (pure and not has_anchors and len(candidates) > len(ordered))
                         or candidate["source_path"] is not None)
                status = "fail" if extra else "review"
                reason = "unexpected identifiable equation" if extra else "unbound equation candidate"
                if candidate["kind"] == "image":
                    asset_status, asset_reason = _image(archive, manifest, candidate, {"graphics": []})
                    if asset_status == "fail":
                        status, reason = asset_status, asset_reason
                extras.append({
                    "epub": {key: value for key, value in candidate.items() if key != "markup"},
                    "status": status, "reason": reason,
                })
    unlabelled_status = "review" if unlabelled else None
    counts = Counter({"pass": 0, "fail": 0, "review": 0})
    counts.update(row["status"] for row in [*detail.values(), *extras])
    if unlabelled_status:
        counts["review"] += 1
    return {
        "status": "fail" if counts["fail"] else "review" if counts["review"] else "pass",
        "candidate_id": evidence_dict.get("candidate_id"),
        "jats_sha256": evidence_dict.get("jats_sha256"),
        "counts": dict(counts),
        "epub_inventory": dict(Counter(candidate["kind"] for candidate in candidates)),
        "provisional_labels": {
            "count": len(provisional),
            "in_source_order": labels_in_order if len(provisional) > 1 else None,
        },
        "formulas": list(detail.values()),
        "extra_candidates": extras,
        "unlabelled_visuals": unlabelled,
        "unlabelled_visuals_status": unlabelled_status,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("epub", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        report = evaluate(args.epub, json.loads(args.evidence.read_text(encoding="utf-8")))
        rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.write_text(rendered, encoding="utf-8")
        else:
            print(rendered, end="")
    except (BadZipFile, ET.ParseError, OSError, ValueError, KeyError, AttributeError, TypeError) as error:
        parser.exit(2, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
