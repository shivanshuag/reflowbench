import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reflowbench.semantic_reference import (
    ReferenceError, adjudicate, build_freeze, collect_seal, digest, validate_graph,
    verify_frozen, write_manifest,
)


def node(key, kind="paragraph", **metadata):
    return {"id": key, "kind": kind, "page": 1, "bbox": [0, 0, 1, 1],
            "text": "Synthetic text", "source_ids": ["line"], **metadata}


def graph():
    return {"version": 1, "id": "test", "pdf_sha256": "pdf",
            "reference_sha256": "reference", "pages": 1, "language": "en",
            "nodes": [node("text")], "order": [], "uncertainties": []}


class SemanticReferenceTests(unittest.TestCase):
    def validate(self, artifact):
        return validate_graph(artifact, "test", "pdf", "reference", 1, {"line": {}})

    def test_source_plan_omission(self):
        artifact = graph()
        artifact["nodes"][0]["source_ids"] = []
        with self.assertRaisesRegex(ReferenceError, "source plan coverage"):
            self.validate(artifact)

    def test_order_cycle(self):
        artifact = graph()
        artifact["order"] = [["text", "text"]]
        with self.assertRaisesRegex(ReferenceError, "cyclic order"):
            self.validate(artifact)

    def test_forged_note_binding(self):
        artifact = graph()
        artifact["nodes"] += [
            node("mark", "noteref", anchor="text", target="note"),
            node("note", "note", marker="mark", placements=["inline"], label="1"),
        ]
        self.validate(artifact)
        artifact["nodes"][1]["target"] = "text"
        with self.assertRaisesRegex(ReferenceError, "noteref target"):
            self.validate(artifact)

    def test_noteref_offset(self):
        artifact = graph()
        marker = node("mark", "noteref", anchor="text", target="note",
                      offset=len(artifact["nodes"][0]["text"]))
        artifact["nodes"] += [
            marker, node("note", "note", marker="mark", placements=["inline"], label="1"),
        ]
        self.validate(artifact)
        for offset in (-1, True, 1.5, marker["offset"] + 1):
            with self.subTest(offset=offset):
                marker["offset"] = offset
                with self.assertRaisesRegex(ReferenceError, "noteref offset"):
                    self.validate(artifact)

    def test_continuation_binding(self):
        artifact = graph()
        continuation = node("suffix", continuation_of="text", join_with=" ")
        artifact["nodes"].append(continuation)
        self.validate(artifact)
        continuation["join_with"] = 1
        with self.assertRaisesRegex(ReferenceError, "continuation join_with"):
            self.validate(artifact)
        continuation.update(join_with="", continuation_of="typo")
        with self.assertRaisesRegex(ReferenceError, "continuation target"):
            self.validate(artifact)
        continuation["continuation_of"] = "text"
        artifact["nodes"][0].update(continuation_of="suffix", join_with=" ")
        with self.assertRaisesRegex(ReferenceError, "cyclic continuations"):
            self.validate(artifact)

    def test_section_and_translation_bindings(self):
        artifact = graph()
        original = artifact["nodes"][0]
        original.update(section=None, translation_of=None, language="ar")
        translation = node("translation", language="en", translation_of="text", section="heading")
        artifact["nodes"] += [
            translation, node("heading", "heading", level=1, parent=None, toc=True),
        ]
        self.validate(artifact)
        translation["section"] = "text"
        with self.assertRaisesRegex(ReferenceError, "section"):
            self.validate(artifact)
        translation["section"] = None
        translation["translation_of"] = "typo"
        with self.assertRaisesRegex(ReferenceError, "translation target"):
            self.validate(artifact)
        translation["translation_of"] = "text"
        original["translation_of"] = "translation"
        with self.assertRaisesRegex(ReferenceError, "cyclic translations"):
            self.validate(artifact)

    def test_review_coverage(self):
        artifact = graph()
        nodes = self.validate(artifact)
        reviewed = {"item": {"page": 1, "kind": "paragraph"}}
        decision = {"version": 1, "id": "test", "adjudicator": "Third",
                    "seal_sha256": "seal", "final_sha256": "final", "items": {},
                    "author_only": {}, "changes": {}, "uncertainties": {}}

        def review():
            return adjudicate(decision, "test", {"author": "First", "blind": "Second"},
                              "seal", "final", artifact, artifact, artifact,
                              nodes, reviewed, nodes)

        with self.assertRaisesRegex(ReferenceError, "reviewer item disposition coverage"):
            review()
        decision["items"]["item"] = {"status": "deferred", "reason": "Ambiguous."}
        with self.assertRaisesRegex(ReferenceError, "unmapped final node coverage"):
            review()
        decision["author_only"]["text"] = {"status": "confirmed", "reason": "PDF checked."}
        self.assertEqual(review()["reviewer_items"], 1)
        decision["seal_sha256"] = "stale"
        with self.assertRaisesRegex(ReferenceError, "adjudication digest"):
            review()

    def test_seal_freeze_and_reverify(self):
        import pymupdf

        with TemporaryDirectory() as temp:
            root = Path(temp)
            pdf_root = root / "pdf"
            packs_root = root / "packs"
            pack = packs_root / "test"
            for folder in (pdf_root, pack, *(root / r for r in ("author", "blind", "final", "decisions"))):
                folder.mkdir(parents=True)
            root.joinpath("ids").write_text("test\n")
            pdf = pdf_root / "test.pdf"
            with pymupdf.open() as document:
                document.new_page()
                document.save(pdf)
            reference = pack / "reference.txt"
            reference.write_text("Synthetic text")
            artifact = graph()
            artifact.update(pdf_sha256=digest(pdf), reference_sha256=digest(reference))
            write_manifest(pack / "plan.json", {"pdf_sha256": digest(pdf),
                           "source_sha256": digest(reference), "elements": [{"id": "line"}]})
            write_manifest(root / "author/test.json", artifact)
            write_manifest(root / "blind/test.json", {
                "version": 1, "id": "test", "pdf_sha256": digest(pdf),
                "reviewer": "blind", "items": [], "uncertainties": [],
                "pages": [{"page": 1, "observations": ["Synthetic page."]}],
            })
            seal, _ = collect_seal(root, pdf_root, packs_root, {"author": "A", "blind": "B"})
            write_manifest(root / "seal.json", seal)
            final = root / "final/test.json"
            write_manifest(final, artifact)
            write_manifest(root / "decisions/test.json", {
                "version": 1, "id": "test", "adjudicator": "C",
                "seal_sha256": digest(root / "seal.json"), "final_sha256": digest(final),
                "items": {}, "changes": {}, "uncertainties": {},
                "author_only": {"text": {"status": "confirmed", "reason": "PDF checked."}},
            })
            manifest = build_freeze(root, pdf_root, packs_root)
            write_manifest(root / "freeze.json", manifest)
            self.assertEqual(verify_frozen(root, pdf_root, packs_root), manifest)
            with self.assertRaises(FileExistsError):
                write_manifest(root / "seal.json", seal)
            blind = root / "blind/test.json"
            blind.write_text(json.dumps(json.loads(blind.read_text())))
            with self.assertRaisesRegex(ReferenceError, "sealed inputs differ"):
                verify_frozen(root, pdf_root, packs_root)
