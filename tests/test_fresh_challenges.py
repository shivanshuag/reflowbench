from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from scripts.local_tools import write_epub as write_text_epub
from reflowbench.epub import read_epub
from scripts.fresh_challenges import break_note, check_cer, check_note, passage_edit, write_epub


class FreshChallengeTests(unittest.TestCase):
    def test_selects_exact_passage_and_deletes_one_character(self):
        passage = "This sentence is long enough for an unambiguous character control."
        graph = {"nodes": [{"id": "paragraph", "kind": "paragraph", "text": passage}]}
        overlay = {"policies": {"paragraph": {"occurrences": 1, "severity": "critical",
                                            "representations": ["text"], "transforms": []}}}
        with TemporaryDirectory() as directory:
            source = Path(directory, "original.epub")
            target = Path(directory, "changed.epub")
            write_text_epub(source, passage, "synthetic", "pymupdf")
            passage_edit(source, target, graph, overlay)
            self.assertEqual(read_epub(target)["text"], passage.replace("sentence", "setence"))
            self.assertEqual(read_epub(source)["text"], passage)

    def test_note_redirect_preserves_text_and_changes_only_one_member(self):
        xhtml = b"""<html xmlns="http://www.w3.org/1999/xhtml"
           xmlns:epub="http://www.idpf.org/2007/ops">
           <head><title>Note control</title></head><body>
           <p>A sentence<a id="m" epub:type="noteref" href="#n">1</a>.</p>
           <aside epub:type="footnote" id="n">A note <a href="#m">return</a></aside>
           </body></html>"""
        with TemporaryDirectory() as directory:
            base = Path(directory, "base.epub")
            linked = Path(directory, "linked.epub")
            broken = Path(directory, "broken.epub")
            write_text_epub(base, "seed", "synthetic", "pymupdf")
            write_epub(base, linked, ("text.xhtml", xhtml))
            break_note(linked, broken)
            self.assertEqual(read_epub(linked)["text"], read_epub(broken)["text"])
            with ZipFile(linked) as before, ZipFile(broken) as after:
                self.assertEqual([name for name in before.namelist()
                                  if before.read(name) != after.read(name)], ["text.xhtml"])
                self.assertIn(b'href="#reflowbench-challenge-missing"', after.read("text.xhtml"))
            with self.assertRaisesRegex(ValueError, "No typed note marker"):
                break_note(broken, Path(directory, "unreachable.epub"))

    def test_fails_when_metric_does_not_change(self):
        cer = {"matched_units": 1, "matched_chars": 10, "matched_edits": 0, "matched_cer": 0}
        with self.assertRaisesRegex(ValueError, "did not increase"):
            check_cer(cer, cer)
        check_cer(cer, cer | {"matched_edits": 1, "matched_cer": 0.1})
        note = {"matched": 1, "expected": 1, "recall": 1}
        with self.assertRaisesRegex(ValueError, "did not cost"):
            check_note(note, note)
        check_note(note, note | {"matched": 0, "recall": 0})
