"""Validate source-only visual evidence, prepare a review sheet, and freeze decisions."""

import argparse
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from html import escape
from pathlib import Path
import base64
import json
import math
import re
import xml.etree.ElementTree as ET

POLICY = "visual-source-v1"
KINDS = {"display-math": "disp-formula", "figure": "fig"}
DECISIONS = {"accept", "reject", "uncertain"}
ATTESTATION = "I independently inspected the source page and crop for each item."


@dataclass
class Preview:
    item: dict
    crop: bytes
    context: bytes | None
    page_size: tuple[float, float]


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _read(path):
    data = path.read_bytes()
    return json.loads(data), sha256(data).hexdigest()


def _hash(data):
    return sha256(data).hexdigest()


def _tag(element):
    return element.tag.rsplit("}", 1)[-1]


def _key(item):
    return item["candidate_id"], item["source_id"]


def _source_file(directory, candidate, suffix, digest):
    _require(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", candidate), "Invalid candidate ID")
    data = (directory / (candidate + suffix)).read_bytes()
    _require(_hash(data) == digest, f"{candidate}: {suffix} differs from pilot pin")
    return data


def _crop_file(directory, path):
    relative = Path(path)
    _require(not relative.is_absolute() and ".." not in relative.parts, "Invalid crop path")
    crop = (directory / relative).resolve()
    _require(crop.is_relative_to(directory.resolve()), "Crop resolves outside manifest directory")
    return crop.read_bytes()


def _png(page, pymupdf, zoom, clip=None):
    pixmap = page.get_pixmap(
        matrix=pymupdf.Matrix(zoom, zoom), clip=clip, colorspace=pymupdf.csRGB,
        alpha=False, annots=False,
    )
    return pixmap.tobytes("png"), pixmap.width, pixmap.height


def validate(manifest_path, pilot_path, pdf_dir, xml_dir, *, context=False):
    """Check every proposal and return the verified, ordered preview subset."""
    import pymupdf

    manifest, manifest_digest = _read(manifest_path)
    pilot, pilot_digest = _read(pilot_path)
    _require(manifest["schema_version"] == 1, "Unsupported manifest schema")
    render = manifest["render"]
    expected = {"engine": "PyMuPDF", "version": pymupdf.VersionBind, "scale": 2,
                "dpi": 144, "colorspace": "RGB", "alpha": False, "annots": False, "format": "png"}
    _require(render == expected, "Render settings or PyMuPDF version differ from policy")
    _require(manifest["pilot_pins_sha256"] == pilot_digest, "Pilot file differs from manifest pin")
    pilot_pins = {pin["candidate_id"]: pin for pin in pilot["drafts"]}
    _require(len(pilot_pins) == len(pilot["drafts"]), "Pilot contains duplicate source pins")
    pins = {pin["candidate_id"]: pin for pin in manifest["source_pins"]}
    _require(len(pins) == len(manifest["source_pins"]) and pins.keys() == pilot_pins.keys(),
             "Manifest must list each pilot source once")
    selection = manifest["preview_ids"]
    _require(selection and len(selection) <= 12 and len(selection) == len(set(selection)),
             "Invalid preview selection")
    verified = {}
    with ExitStack() as stack:
        sources = {}
        for candidate, pin in pins.items():
            trusted = pilot_pins[candidate]
            for field in ("doi", "pdf_sha256", "jats_sha256"):
                _require(pin[field] == trusted[field], f"{candidate}: {field} differs from pilot pin")
            pdf = _source_file(pdf_dir, candidate, ".pdf", trusted["pdf_sha256"])
            xml = _source_file(xml_dir, candidate, ".xml", trusted["jats_sha256"])
            article = ET.fromstring(xml)
            elements = {}
            for element in article.iter():
                if source_id := element.get("id"):
                    elements.setdefault(source_id, []).append(element)
            document = stack.enter_context(pymupdf.open(stream=pdf, filetype="pdf"))
            sources[candidate] = document, elements

        page_images = {}
        identities = set()
        for item in manifest["proposals"]:
            key = _key(item)
            proposal_id = item["proposal_id"]
            _require(key not in identities and proposal_id not in verified, f"{key}: duplicate proposal")
            identities.add(key)
            _require(item["review_status"] == "unreviewed", f"{key}: invalid proposal status")
            document, elements = sources[key[0]]
            matches = elements.get(key[1], [])
            _require(len(matches) == 1 and _tag(matches[0]) == KINDS.get(item["kind"]),
                     f"{key}: JATS identity or kind mismatch")
            label = matches[0].find("./{*}label")
            source_label = " ".join("".join(label.itertext()).split()) if label is not None else ""
            _require(item["label"] == source_label, f"{key}: JATS label mismatch")
            page_number = item["page"]
            _require(type(page_number) is int and 1 <= page_number <= len(document),
                     f"{key}: invalid page")
            page = document[page_number - 1]
            bbox = item["bbox_pt"]
            _require(len(bbox) == 4 and all(type(v) in (int, float) and math.isfinite(v) for v in bbox),
                     f"{key}: invalid bbox")
            rect = pymupdf.Rect(bbox)
            _require(not rect.is_empty and page.rect.contains(rect), f"{key}: bbox outside page")
            crop = _crop_file(manifest_path.parent, item["crop_path"])
            reproduced, width, height = _png(page, pymupdf, 2, rect)
            _require(_hash(crop) == item["sha256"] and crop == reproduced and
                     (width, height) == (item["width_px"], item["height_px"]),
                     f"{key}: crop differs from pinned source rendering")
            page_image = None
            if context and proposal_id in selection:
                page_key = key[0], page_number
                if page_key not in page_images:
                    page_images[page_key] = _png(page, pymupdf, 1.25)[0]
                page_image = page_images[page_key]
            verified[proposal_id] = Preview(item, crop, page_image, (page.rect.width, page.rect.height))
    _require(set(selection) <= verified.keys(), "Preview selects an unknown proposal")
    identity = {
        "policy_version": POLICY,
        "manifest_sha256": manifest_digest,
        "pilot_sha256": pilot_digest,
    }
    return identity, [verified[key] for key in selection]


def _image(data, alt):
    return f'<img alt="{escape(alt)}" src="data:image/png;base64,{base64.b64encode(data).decode()}">'


def review_sheet(identity, previews):
    """Return a standalone HTML sheet whose exported JSON records manual decisions."""
    record = {
        **identity,
        "reviewer": "",
        "reviewer_kind": "human",
        "attestation": ATTESTATION,
        "items": [
            {"candidate_id": preview.item["candidate_id"], "source_id": preview.item["source_id"],
             "crop_sha256": preview.item["sha256"]}
            for preview in previews
        ],
    }
    cards = []
    for preview in previews:
        item = preview.item
        candidate, source = _key(item)
        box = ", ".join(str(v) for v in item["bbox_pt"])
        width, height = preview.page_size
        x0, y0, x1, y1 = item["bbox_pt"]
        overlay = (f"left:{x0 / width:.4%};top:{y0 / height:.4%};"
                   f"width:{(x1 - x0) / width:.4%};height:{(y1 - y0) / height:.4%}")
        cards.append(f"""<section>
<h2>{escape(item["kind"])} {escape(item["label"])} · {escape(source)}</h2>
<p>{escape(candidate)} · PDF page {item["page"]} · Crop bounds in points ({box})</p>
<div class="evidence"><figure><figcaption>Exact crop</figcaption>{_image(preview.crop, "Exact crop")}</figure>
<figure><figcaption>Full source page</figcaption><div class="page">{_image(preview.context, "Full PDF page")}
<div class="outline" style="{overlay}"></div></div></figure></div>
<label>Decision <select required><option value="">Choose</option>
<option value="accept">Accept</option><option value="reject">Reject</option>
<option value="uncertain">Uncertain</option></select></label>
<label>Reason <textarea class="reason" required></textarea></label>
<label>Uncertainty <textarea class="uncertainty" required placeholder="Enter None if there is no uncertainty"></textarea></label>
</section>""")
    record_json = json.dumps(record).replace("<", "\\u003c")
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Visual source review</title><style>
body {{ margin: auto; padding: 1.5rem; max-width: 90rem; font: 1rem system-ui; color: #17242e; }}
section {{ margin: 1.5rem 0; padding: 1rem; border: 1px solid #a7b3bd; }}
.evidence {{ display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,24rem),1fr)); gap: 1rem; }}
figure {{ margin: 0; }} img {{ max-width: 100%; border: 1px solid #a7b3bd; }}
.page {{ position: relative; width: fit-content; max-width: 100%; }}
.page img {{ display: block; border: 0; }}
.outline {{ position: absolute; border: 2px solid #b52c16; box-sizing: border-box; pointer-events: none; }}
label {{ display: block; margin: 1rem 0; }} textarea {{ display: block; width: 100%; box-sizing: border-box; }}
</style><h1>Visual source review</h1>
<p>Check each crop against the full source page for identity, completeness, and surrounding content.
Record a reason and any uncertainty for every decision.</p>
<form>
{"".join(cards)}
<label>Reviewer <input id="reviewer" required></label>
<label><input id="signed" type="checkbox" required> {ATTESTATION}</label>
<button type="submit">Export decisions</button>
</form><script type="application/json" id="record">{record_json}</script>
<script>
document.querySelector("form").addEventListener("submit", (event) => {{
    event.preventDefault();
    const record = JSON.parse(document.getElementById("record").textContent);
    record.reviewer = document.getElementById("reviewer").value.trim();
    document.querySelectorAll("section").forEach((section, index) => {{
        const item = record.items[index];
        item.decision = section.querySelector("select").value;
        item.reason = section.querySelector(".reason").value.trim();
        item.uncertainty = section.querySelector(".uncertainty").value.trim();
    }});
    const file = new Blob([JSON.stringify(record, null, 2) + "\\n"], {{type: "application/json"}});
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = "visual-decisions.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}});
</script></html>
"""


def freeze(identity, previews, decisions_path):
    """Require a signed-off decision for each verified preview and preserve its scope."""
    decisions, digest = _read(decisions_path)
    _require(all(decisions.get(key) == value for key, value in identity.items()),
             "Decisions reference different inputs or policy")
    reviewer = decisions.get("reviewer")
    _require(isinstance(reviewer, str) and reviewer.strip() and
             decisions.get("attestation") == ATTESTATION, "Reviewer sign-off is required")
    reviewer_kind = decisions.get("reviewer_kind")
    _require(reviewer_kind in {"human", "machine"}, "Reviewer kind must be human or machine")
    reviewed = {}
    for item in decisions["items"]:
        key = _key(item)
        _require(key not in reviewed, f"{key}: duplicate decision")
        reviewed[key] = item
    _require(set(reviewed) == {_key(preview.item) for preview in previews},
             "Decisions must cover exactly the preview scope")
    outcomes = []
    for preview in previews:
        item = preview.item
        key = _key(item)
        decision = reviewed[key]
        _require(decision["crop_sha256"] == item["sha256"], f"{key}: reviewed crop differs")
        _require(decision["decision"] in DECISIONS, f"{key}: invalid decision")
        for field in ("reason", "uncertainty"):
            value = decision[field]
            _require(isinstance(value, str) and value.strip(), f"{key}: {field} is required")
        outcomes.append({
            "proposal": item,
            **{field: decision[field] for field in ("decision", "reason", "uncertainty")},
        })
    return {
        "schema_version": 1,
        **identity,
        "decisions_sha256": digest,
        "reviewer": reviewer.strip(),
        "reviewer_kind": reviewer_kind,
        "attestation": ATTESTATION,
        "scope": "source-preview",
        "items": outcomes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("validate", "sheet", "freeze"))
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--pilot", type=Path, default=Path("docs/source-draft-pilot.json"))
    parser.add_argument("--pdf-dir", type=Path, required=True)
    parser.add_argument("--xml-dir", type=Path, required=True)
    parser.add_argument("--decisions", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.action != "validate" and args.output is None:
        parser.error("--output is required for sheet or freeze")
    if args.action == "freeze" and args.decisions is None:
        parser.error("--decisions is required for freeze")
    try:
        identity, previews = validate(args.manifest, args.pilot, args.pdf_dir, args.xml_dir,
                                      context=args.action == "sheet")
        if args.action == "validate":
            print(json.dumps({**identity, "verified_preview_count": len(previews)}, indent=2))
            return
        if args.action == "sheet":
            result = review_sheet(identity, previews)
        else:
            result = json.dumps(freeze(identity, previews, args.decisions), indent=2) + "\n"
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(result)
    except (ImportError, OSError, ValueError, KeyError, TypeError, ET.ParseError) as error:
        parser.exit(1, f"Visual evidence check failed: {error}\n")


if __name__ == "__main__":
    main()
