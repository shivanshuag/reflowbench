"""Exercise the production scores with isolated edits to freshly converted EPUBs."""

import argparse
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from reflowbench import layer_content, semantic_score
from reflowbench.epub import _label, read_epub
from scripts.content_run import measure
from scripts.effective_pilot import LOCK_PIN, TOOLS, effective_state, score_reference
from scripts.fresh_run import sha256
from scripts.matrix_run import artifact, ledger
from scripts.reviewed_comparison import require, write_new
from scripts.semantic_pilot import bind_output, checked_json, matrix_documents

DOCUMENT = "civic-wmde-cc-guide"


def write_epub(source, target, replacement=None):
    with ZipFile(source) as old, ZipFile(target, "x") as new:
        names = old.namelist()
        require(len(names) == len(set(names)) and "mimetype" in names, "Invalid EPUB members")
        if replacement:
            require(replacement[0] in names, "Edited member missing")
        new.writestr(ZipInfo("mimetype"), old.read("mimetype"), ZIP_STORED)
        for name in sorted(set(names) - {"mimetype"}, reverse=True):
            value = replacement[1] if replacement and replacement[0] == name else old.read(name)
            new.writestr(ZipInfo(name), value, ZIP_DEFLATED, compresslevel=1)


def edit_document(epub, scratch, member, change):
    with ZipFile(epub) as archive:
        root = ET.fromstring(archive.read(member))
    change(root)
    write_epub(epub, scratch, (member, ET.tostring(root, encoding="utf-8")))


def passage_edit(epub, scratch, graph, overlay):
    rows, _, _ = layer_content.obligations(graph, overlay["policies"])
    units = [{"id": str(index), "text": phrase}
             for index, phrase in enumerate(_label(text) for text, quota, _, _ in rows
                                            for _ in range(quota)) if phrase]
    original = _label(read_epub(epub)["text"])
    _, details = measure(units, original, False)
    exact = {match["id"]: units[int(match["id"])]["text"]
             for match in details["alignment"]["matches"] if match["edits"] == 0}
    phrases = sorted(set(exact.values()), key=lambda value: (-len(value), value))
    roots, _ = semantic_score._read(epub)
    for phrase in phrases:
        if len(phrase) < 36 or original.count(phrase) != 1:
            continue
        word = re.search(r"[A-Za-z]{5,}", phrase)
        if word is None:
            continue
        offset = word.start() + 2
        for member, body in roots.items():
            for index, node in enumerate(body.iter()):
                for field in ("text", "tail"):
                    value = getattr(node, field) or ""
                    start = value.find(phrase)
                    if start < 0:
                        continue
                    position = start + offset

                    def delete(root):
                        elements = list(root.find("{*}body").iter())
                        target = elements[index]
                        require(getattr(target, field) == value, "Text slot changed")
                        setattr(target, field, value[:position] + value[position + 1:])

                    edit_document(epub, scratch, member, delete)
                    start = original.index(phrase) + offset
                    expected = original[:start] + original[start + 1:]
                    require(_label(read_epub(scratch)["text"]) == expected,
                            "Text edit changed more than the selected character")
                    return
    raise ValueError("No exact, uniquely aligned passage with an editable character")


def break_note(epub, scratch):
    roots, _ = semantic_score._read(epub)
    spine = semantic_score.Spine(roots)
    for member, body in roots.items():
        for index, marker in enumerate(body.iter()):
            if marker not in spine.path or not semantic_score._noteref(marker):
                continue
            target = spine.resolve(member, marker)
            if target is None:
                continue
            note = next((node for node in spine.ancestors(target) if semantic_score._note(node)), None)
            if note is None or not any(spine.resolve(spine.path[node], node) is marker
                                       for node in note.iter()
                                       if node in spine.path and node.get("href")):
                continue
            href = marker.attrib["href"]
            url = urlsplit(href)
            fragment = "reflowbench-challenge-missing"
            require(all(key[1] != fragment for key in spine.ids), "Challenge fragment already used")

            def redirect(root):
                node = list(root.find("{*}body").iter())[index]
                require(node.attrib["href"] == href, "Note link changed")
                node.set("href", urlunsplit(url._replace(fragment=fragment)))

            edit_document(epub, scratch, member, redirect)
            require(read_epub(epub)["text"] == read_epub(scratch)["text"],
                    "Broken link changed reader text")
            return
    raise ValueError("No typed note marker with a working forward link and backlink")


def check_cer(before, after):
    require(before["matched_chars"] > 0 and before["matched_cer"] is not None,
            "No positive text match")
    require(after["matched_units"] == before["matched_units"]
            and after["matched_chars"] == before["matched_chars"]
            and after["matched_edits"] == before["matched_edits"] + 1
            and after["matched_cer"] > before["matched_cer"],
            "One-character deletion did not increase aligned CER by one edit")


def check_note(before, after):
    require(before["matched"] > 0 and before["recall"] > 0, "No working note round trip")
    require(after["expected"] == before["expected"]
            and after["matched"] == before["matched"] - 1
            and after["recall"] < before["recall"], "Broken note link did not cost one round trip")


def build(root, matrix_pin):
    work = root / "work"
    runs = work / "rerun5"
    lock = checked_json(work / "recheck5/lock.json", LOCK_PIN, "Element review lock")
    matrix, digest = matrix_documents(runs / "matrix.json")
    require(digest == matrix_pin and DOCUMENT in matrix, "Fresh matrix pin differs")
    metadata = checked_json(runs / "matrix.json", matrix_pin, "Fresh matrix")["tools"]
    inputs = lock["inputs"]
    layer_freeze = "work/layers5/freeze.json"
    layer_pins = checked_json(root / layer_freeze, inputs[layer_freeze], "Layer freeze")["documents"]
    semantic_pins = checked_json(
        work / "semantic5/freeze.json", inputs["work/semantic5/freeze.json"], "Semantic freeze",
    )["documents"][DOCUMENT]
    source = matrix[DOCUMENT]["source_sha256"]
    require(all(source[key] == semantic_pins[f"{key}_sha256"]
                for key in ("pdf", "reference", "plan", "evidence")), "Source pins differ")
    graph_pin = lock["effective_sha256"][DOCUMENT]
    graph = checked_json(work / "recheck5/effective" / f"{DOCUMENT}.json", graph_pin, "Effective graph")
    overlay = checked_json(work / "layers5/final" / f"{DOCUMENT}.json",
                           layer_pins[DOCUMENT]["final_sha256"], "Layer overlay")
    reference_state = effective_state(semantic_pins, {
        "inherited_semantic_deferrals": graph["element_review"]["summary"]["inherited_semantic_deferrals"],
    })
    record = {"id": DOCUMENT, "sha256": source}
    result = {}
    with TemporaryDirectory(prefix="reflowbench-challenges-") as directory:
        for tool in TOOLS:
            folder = runs / tool
            identity, entries = ledger(folder, tool, [record])
            require(identity == metadata[tool], f"Fresh ledger pin differs for {tool}")
            pin = matrix[DOCUMENT]["tools"][tool]["artifact"]
            entry = entries[DOCUMENT]
            require(entry["reused"] is False and artifact(folder, DOCUMENT, entry)[0] == pin
                    and pin["status"] == "returned", f"Fresh output pin differs for {tool}")
            epub, _ = bind_output(folder, DOCUMENT, pin)

            def score(path):
                return score_reference(path, graph, overlay, reference_state, {}, {})

            original = score(epub)
            repacked = Path(directory) / f"{tool}-repacked.epub"
            write_epub(epub, repacked)
            repacked_sha = sha256(repacked)
            require(repacked_sha != pin["epub_sha256"] and score(repacked) == original,
                    f"Score changed on repacking {tool}")
            scratched = Path(directory) / f"{tool}-missing-character.epub"
            passage_edit(epub, scratched, graph, overlay)
            before = original["content"]["aligned"]
            after = score(scratched)["content"]["aligned"]
            check_cer(before, after)
            result[tool] = {
                "original_sha256": pin["epub_sha256"],
                "repack": {"sha256": repacked_sha, "all_scores_preserved": True},
                "character_deletion": {"sha256": sha256(scratched), "before": before, "after": after},
            }
            if tool == "vermicell":
                damaged = Path(directory) / "vermicell-broken-note.epub"
                break_note(epub, damaged)
                before = original["semantic"]["notes"]["internal_typed_round_trip"]
                revised = score(damaged)
                after = revised["semantic"]["notes"]["internal_typed_round_trip"]
                check_note(before, after)
                require(revised["content"] == original["content"], "Broken note link changed text scores")
                result[tool]["broken_note"] = {
                    "sha256": sha256(damaged), "before": before, "after": after,
                    "content_scores_preserved": True,
                }
            bind_output(folder, DOCUMENT, pin)
    require(set(result) == {"calibre", "pymupdf", "vermicell"}
            and "broken_note" in result["vermicell"], "Challenge cases incomplete")
    return {"version": 1, "official": False, "document": DOCUMENT, "tools": result,
            "fresh_matrix_sha256": digest, "effective_graph_sha256": graph_pin}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix-sha256", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    write_new(args.out, build(Path.cwd(), args.matrix_sha256))


if __name__ == "__main__":
    main()
