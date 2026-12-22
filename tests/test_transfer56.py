from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pymupdf

from scripts import fresh25, fresh_structure, reassess, table_alignment, transfer56
from scripts.prospective20 import report_references
from scripts.reviewed_comparison import digest, json_bytes
from tests.test_layer_content import make_epub


class Transfer56Tests(TestCase):
    def test_draw_uses_public_ids_and_minimum_digest_across_tools(self):
        def case(tool, document, before="unknown", after="unknown"):
            return {"axis": "prose", "tool": tool, "document_id": document,
                    "obligation_id": "paragraph-2", "before": before, "after": after}

        candidates = [case("calibre", "one"), case("vermicell", "two")]
        changed = case("pymupdf", "three", after="passed")
        figure = {"axis": "figure", "tool": "calibre", "document_id": "one",
                  "obligation_id": "5", "status": "uncovered"}
        population = [*candidates, changed, figure]
        samples = transfer56.sample_cases(population)
        self.assertEqual(samples, transfer56.sample_cases(reversed(population)))
        populated = [row for row in samples if row["population"]]
        unchanged, = [row for row in populated if row["population"] == 2]

        def rank(row):
            key = "rb56|{axis}|{tool}|{document_id}|{obligation_id}".format(**row)
            return sha256(key.encode("utf-8")).hexdigest()

        winner = min(candidates, key=rank)
        self.assertEqual(unchanged["draw"], {**winner, "sha256": rank(winner)})
        self.assertIn({**changed, "sha256": rank(changed)}, [row["draw"] for row in populated])
        self.assertIn({**figure, "sha256": rank(figure)}, [row["draw"] for row in populated])
        self.assertTrue(any(row["axis"] == "table" and row["population"] == 0 for row in samples))

    def test_object_cases_include_abstentions_and_use_final_table_alignment(self):
        sources = {"tables": [{"node": 3, "status": "pdf_attested"}],
                   "figures": [{"node": 9, "status": "uncovered"}]}
        pins = {"calibre": {"status": "returned"}, "pymupdf": {"status": "refused"}}
        unresolved = table_alignment.UNRESOLVED
        outputs = {"calibre": {"status": "returned", "tables": {"3": {"status": unresolved}}, "figures": {}},
                   "pymupdf": {"status": "refused", "tables": {}, "figures": {}}}
        aligned = {"calibre": {"3": {"previous": unresolved, "status": table_alignment.PAIRED}}, "pymupdf": {}}
        cases = list(transfer56.object_cases("doc", pins, sources, outputs, aligned))
        self.assertEqual([(row["tool"], row["obligation_id"], row["status"]) for row in cases], [
            ("calibre", "3", table_alignment.PAIRED), ("pymupdf", "3", "refused"),
            ("calibre", "9", "uncovered"), ("pymupdf", "9", "uncovered"),
        ])
        aligned["calibre"] = {}
        with self.assertRaisesRegex(ValueError, "alignment inventory"):
            list(transfer56.object_cases("doc", pins, sources, outputs, aligned))

    def test_frozen_source_code_gate_and_script_names(self):
        self.assertEqual(transfer56.script_codes("مرحبا বাংলা हिन्दी ᐊᓭ 中文 Київ ሰላም English"),
                         ["Arab", "Beng", "Cans", "Cyrl", "Deva", "Ethi", "Hani", "Latn"])
        with self.assertRaisesRegex(ValueError, "Frozen code differs"):
            transfer56.check_code({"scripts.reassess": "0" * 64})

    def test_round_replays_bound_archive_with_empty_artifact(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pdfs").mkdir()
            text = "Here is a complete passage documenting the result."
            with pymupdf.open() as document:
                document.new_page().insert_text((50, 70), text)
                pdf = document.tobytes()
            (root / "pdfs" / "synthetic.pdf").write_bytes(pdf)
            reference = {"prose": [{"id": "paragraph-1", "kind": "paragraph", "text": text}],
                         "math": [], "evidence": {"source_tables": 1, "source_figures": 1}}
            row = {"id": "synthetic", "pdf_sha256": digest(pdf), "source_sha256": digest(b"source"),
                   "source_kind": "html", "publisher": "Synthetic Press", "stratum": "open-book"}
            rows, refs = [row], {row["id"]: reference}
            references = report_references(rows, refs)

            def save(name, report):
                path = root / f"{name}.json"
                data = json_bytes(report)
                path.write_bytes(data)
                return path, digest(data)

            selection, selection_sha = save("selection", {"documents": rows})
            frozen = {"selection_sha256": selection_sha, "documents": references,
                      "converter_versions": fresh25.VERSIONS,
                      "scoring_code_sha256": {"scripts.fresh25": digest(Path(fresh25.__file__).read_bytes())}}
            lock, lock_sha = save("lock", frozen)
            archived, tools, statuses = {}, {}, {}
            for tool in reassess.TOOLS:
                folder = root / tool
                folder.mkdir()
                epub = folder / "synthetic.epub"
                empty = tool == reassess.TOOLS[0]
                make_epub(epub, "<p></p>" if empty else f"<p>{text}</p>")
                epub_hash = digest(epub.read_bytes())
                data = json_bytes({"id": "synthetic", "tool": {"name": tool, "version": fresh25.VERSIONS[tool]},
                                   "source_sha256": row["pdf_sha256"], "output_sha256": epub_hash,
                                   "status": "emitted"}).replace(b"\n", b" ")
                (folder / "run.jsonl").write_bytes(data + b"\n")
                tools[tool] = {"version": fresh25.VERSIONS[tool], "ledger_sha256": digest(data + b"\n")}
                result, _ = fresh25.assess(epub, reference, [text + "\n"])
                status = "empty" if empty else "returned"
                archived[tool] = {"artifact": {"epub_sha256": epub_hash, "status": status}, **result}
                statuses[tool] = {"status": status, "tables": {}, "figures": {}}

            binding = {"selection_sha256": selection_sha, "reference_lock_sha256": lock_sha}
            archive, archive_sha = save("archive", {
                **binding, "tools": tools, "common_scored": {"ids": ["synthetic"]},
                "documents": [{"id": "synthetic", "tools": archived, "reference": references["synthetic"]}],
            })
            binding.update(archive_sha256=archive_sha)
            articles, articles_sha = save("articles", {
                **binding, "archive_tools": tools,
                "diagnostic_sha256": digest(Path(fresh_structure.__file__).read_bytes()),
                "documents": [{"id": "synthetic", "tools": statuses, "sources": {"tables": [], "figures": []}}],
            })
            books, _ = save("books", {**binding, "archive_tools": tools, "documents": [{
                "id": "synthetic",
                "tables": [{"id": "table-1", "status": "pdf_attested"}],
                "figures": [{"node": "figure-1", "status": "uncovered"}],
                "tools": {tool: {**result, "tables": {"table-1": {"status": "native_structure_review"}}}
                          for tool, result in statuses.items()},
            }]})
            alignment, _ = save("alignment", {
                **binding, "baseline_sha256": articles_sha,
                "diagnostic_sha256": digest(Path(table_alignment.__file__).read_bytes()),
                "documents": [{"id": "synthetic", "tools": {tool: {} for tool in tools}}],
            })
            rebuilt = {**frozen, "scoring_code_sha256": {**frozen["scoring_code_sha256"], "scripts.extra": "extra"}}
            with patch("scripts.transfer56.fresh25.frozen_inputs", return_value=(rows, refs, rebuilt)):
                args = (selection, lock, root, root, archive, articles, books, alignment)
                report = transfer56.run(*args)
                self.assertEqual(report["common"]["ids"], ["synthetic"])
                self.assertEqual(report["sample_coverage"]["scripts"], {"Latn": 4})
                self.assertEqual(report["changes"], [])
                objects = {group["axis"]: group["draw"]["obligation_id"] for group in report["sample"]
                           if group["axis"] in {"table", "figure"} and group["population"]}
                self.assertEqual(objects, {"table": "table-1", "figure": "figure-1"})
                archive.write_bytes(archive.read_bytes() + b"\n")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    transfer56.run(*args)
