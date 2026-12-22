import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import prospective_convert as convert
from scripts.reviewed_comparison import digest


class ProspectiveConvertTest(unittest.TestCase):
    def test_source_preflight_and_existing_output_guard(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            pdfs, sources = root / "pdfs", root / "sources"
            pdfs.mkdir()
            sources.mkdir()
            identifier = "sbc-test"
            pdf = pdfs / f"{identifier}.pdf"
            source = sources / f"{identifier}.html"
            pdf.write_bytes(b"pdf")
            source.write_bytes(b"publisher")
            selection = root / "selection.json"
            manifest = json.dumps({"documents": [{"id": identifier, "pdf_sha256": digest(b"pdf"),
                                                   "source_sha256": digest(b"publisher")}]}).encode()
            selection.write_bytes(manifest)
            args = argparse.Namespace(selection=selection, pdfs=pdfs, sources=sources,
                                      output=root, calibre=root / "calibre-bin", vermicell_repo=root)
            commands = {tool: [tool] for tool in convert.TOOLS}
            with (patch.object(convert, "SELECTION_PIN", digest(manifest)),
                  patch.object(convert, "converter_commands", return_value=commands) as preflight,
                  patch.object(convert, "run_engine") as engine):
                source.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "Pinned publisher source differs"):
                    convert.run(args)
                preflight.assert_not_called()
                engine.assert_not_called()
                source.write_bytes(b"publisher")
                output = root / "calibre"
                output.symlink_to(root / "missing", target_is_directory=True)
                with self.assertRaisesRegex(ValueError, "Converter output already exists"):
                    convert.run(args)
                engine.assert_not_called()
                output.unlink()
                convert.run(args)
                self.assertEqual(engine.call_count, 3)
                self.assertEqual({call.args[0] for call in engine.call_args_list}, set(convert.TOOLS))
                self.assertEqual(engine.call_args.args[-1], [
                    {"id": identifier, "source_sha256": {"pdf": digest(b"pdf")}},
                ])

    def test_dirty_converter_rejected_before_running_version_command(self):
        with patch.object(convert.subprocess, "check_output",
                          side_effect=[convert.VERSIONS["vermicell"] + "\n", " M converter\n"]) as command:
            with self.assertRaisesRegex(ValueError, "Expected a clean Vermicell checkout"):
                convert.converter_commands(Path("/calibre"), Path("/vermicell"))
        self.assertEqual(command.call_count, 2)


if __name__ == "__main__":
    unittest.main()
