from hashlib import sha256
import json
import xml.etree.ElementTree as ET

import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

if importlib.util.find_spec("pymupdf") is None:
    raise unittest.SkipTest("PyMuPDF is required for visual source tests")

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("visual_sources", ROOT / "scripts" / "visual_sources.py")
sources = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = sources
SPEC.loader.exec_module(sources)


class VisualSourceTests(unittest.TestCase):
    def test_source_only_manifest_is_deterministic(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        tmp_path = Path(temporary.name)
        xml = tmp_path / "pilot.xml"
        xml.write_text(
            """<article><body>
            <disp-formula id="e1"><label>(1)</label><math/></disp-formula>
            <disp-formula id="e2"><label>(2)</label><math><mtable>
              <mtr/><mtr/>
            </mtable></math></disp-formula>
            <disp-formula id="e3"><label>(3)</label><math/></disp-formula>
            <disp-formula id="e4"><math/></disp-formula>
            </body></article>"""
        )
        with pymupdf.open() as document:
            page = document.new_page(width=612, height=792)
            page.insert_text((36, 110), "This synthetic paragraph provides the left boundary of the figure and equation text area for testing.")
            page.insert_text((255, 145), "a = b")
            page.insert_text((562, 145), "(1)")
            page.insert_text((562, 210), "(3)")
            page.insert_text((562, 260), "(3)")
            pdf = tmp_path / "pilot.pdf"
            document.save(pdf)
        pins = tmp_path / "pins.json"
        pins.write_text(json.dumps({"drafts": [{
            "candidate_id": "pilot", "doi": "synthetic-test",
            "pdf_sha256": sources.sha256_file(pdf),
            "jats_sha256": sources.sha256_file(xml),
        }]}))
        output = tmp_path / "output"
        manifest = sources.build(pins, tmp_path, tmp_path, output)
        assert manifest["preview_ids"] == ["e1"]
        proposal, = manifest["proposals"]
        assert proposal["review_status"] == "unreviewed"
        assert proposal["page"] == 1
        assert proposal["bbox_pt"][2] < proposal["anchor_bbox_pt"][0]
        assert sha256((output / proposal["crop_path"]).read_bytes()).hexdigest() == proposal["sha256"]
        assert {row["source_id"]: row["reason"] for row in manifest["skipped"]} == {
            "e2": "multiline_mathml", "e3": "ambiguous_pdf_label",
            "e4": "missing_or_unsupported_numbered_label",
        }
        second = tmp_path / "second"
        sources.build(pins, tmp_path, tmp_path, second)
        assert (output / "manifest.json").read_bytes() == (second / "manifest.json").read_bytes()
        with self.assertRaises(FileExistsError):
            sources.build(pins, tmp_path, tmp_path, output)
        xml.write_text("<article/>")
        with self.assertRaisesRegex(ValueError, "Source pin mismatch"):
            sources.build(pins, tmp_path, tmp_path, tmp_path / "rejected")
        assert not (tmp_path / "rejected").exists()


    def test_figure_box_rejects_overlapping_images_and_intervening_text(self):
        rect = pymupdf.Rect
        caption = sources.Line("Fig 1. Caption", rect(36, 207, 220, 218))
        image = rect(36, 70, 290, 201)
        page = rect(0, 0, 612, 792)
        assert sources.figure_box(caption, [caption], page, [image]) == image
        assert sources.figure_box(caption, [caption], page, [image, rect(60, 90, 100, 120)]) is None
        stray = sources.Line("Other content", rect(36, 202, 90, 206))
        assert sources.figure_box(caption, [caption, stray], page, [image]) is None


    def test_single_row_mathml_table_is_eligible(self):
        element = ET.fromstring(
            '<disp-formula id="e1"><math><mtable><mtr/></mtable></math></disp-formula>'
        )
        assert sources.source_review(element, "display-math", "(1)") is None

    def test_boundary_check_detects_ink_omitted_by_crop_geometry(self):
        with pymupdf.open() as document:
            page = document.new_page()
            box = pymupdf.Rect(50, 50, 100, 80)
            page.draw_line((60, 57), (60, 72), width=1)
            page.draw_line((70, 81), (70, 85), width=1)
            crop = sources.render_crop(page, box)
            self.assertFalse(sources.crosses_crop_boundary(page, crop))

            page.draw_line((90, 75), (90, 83), width=1)
            crop = sources.render_crop(page, box)
            self.assertTrue(sources.crosses_crop_boundary(page, crop))
