import hashlib
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

try:
    from PIL import Image, ImageDraw
except ImportError as exc:
    raise unittest.SkipTest("Pillow is required for visual matching tests") from exc

from reflowbench.visual_freeze import ATTESTATION, POLICY
from reflowbench.visual_match import main, match, raster, spine_images


def formula(operator="+"):
    image = Image.new("RGB", (320, 80), "white")
    draw = ImageDraw.Draw(image)
    draw.line((30, 52, 58, 24), fill="black", width=4)
    draw.line((30, 24, 58, 52), fill="black", width=4)
    draw.line((87, 38, 111, 38), fill="black", width=4)
    if operator == "+":
        draw.line((99, 26, 99, 50), fill="black", width=4)
    draw.line((148, 24, 161, 41, 174, 24), fill="black", width=4)
    draw.line((161, 41, 153, 54), fill="black", width=4)
    draw.line((200, 33, 229, 33), fill="black", width=4)
    draw.line((200, 43, 229, 43), fill="black", width=4)
    draw.ellipse((252, 23, 272, 53), outline="black", width=4)
    return image


def outcome(refs, actual):
    return match([({"candidate_id": str(i)}, raster(img)) for i, img in enumerate(refs)],
                 [({"image_id": str(i)}, raster(img)) for i, img in enumerate(actual)])


class VisualMatchTests(unittest.TestCase):
    def test_exact_and_unlabeled(self):
        row, = outcome([formula()], [formula()])
        self.assertEqual(row["status"], "exact_pixels")
        self.assertEqual(row["selected_image_id"], "0")

    def test_resolution_and_margins_go_to_review(self):
        resized = formula().resize((640, 160), Image.Resampling.LANCZOS)
        expanded = Image.new("RGB", (670, 196), "white")
        expanded.paste(resized, (22, 6))
        row, = outcome([formula()], [expanded])
        self.assertEqual(row["status"], "review")
        self.assertEqual(row["reason"], "scale_margin_or_rendering_difference")

    def test_changed_operator_goes_to_review(self):
        row, = outcome([formula()], [formula("-")])
        self.assertEqual(row["status"], "review")
        self.assertEqual(row["reason"], "possible_local_content_change")

    def test_clipped_formula_never_matches_exactly(self):
        row, = outcome([formula()], [formula().crop((0, 0, 249, 80))])
        self.assertEqual(row["status"], "no_plausible_raster")

    def test_transparency_is_not_exact_despite_white_compositing(self):
        image = formula().convert("RGBA")
        image.putpixel((0, 0), (255, 255, 255, 0))
        row, = outcome([formula()], [image])
        self.assertEqual(row["status"], "review")

    def test_duplicate_raster_and_competing_references_are_ambiguous(self):
        row, = outcome([formula()], [formula(), formula()])
        self.assertEqual(row["status"], "ambiguous")
        rows = outcome([formula(), formula()], [formula()])
        self.assertEqual([row["status"] for row in rows], ["ambiguous", "ambiguous"])
        self.assertTrue(all(row["selected_image_id"] is None for row in rows))

    def test_exact_match_owns_image_before_approximate_match(self):
        changed, exact = outcome([formula("-"), formula()], [formula()])
        self.assertEqual(changed["reason"], "claimed_by_exact_match")
        self.assertEqual(exact["selected_image_id"], "0")

    def test_missing_image(self):
        row, = outcome([formula()], [])
        self.assertEqual(row["status"], "no_plausible_raster")

    def test_spine_images_include_repeated_occurrences_and_decode_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "book.epub"
            png = Path(directory) / "eq.png"
            formula().save(png)
            with ZipFile(path, "w") as archive:
                archive.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="book.opf"/></rootfiles></container>')
                archive.writestr("book.opf", '<package><manifest><item id="chapter" href="text/chapter.xhtml"/></manifest><spine><itemref idref="chapter"/></spine></package>')
                archive.writestr("text/chapter.xhtml", '<html><body><img src="../eq.png"/><img src="../eq.png"/><img src="../missing.png"/><div hidden=""><img src="../eq.png"/></div></body></html>')
                archive.write(png, "eq.png")
            images, issues = spine_images(path)
        self.assertEqual(len(images), 2)
        self.assertNotEqual(images[0][0]["image_id"], images[1][0]["image_id"])
        self.assertEqual([issue["reason"] for issue in issues], ["unreadable_raster"])


    def test_frozen_scope_skips_uncovered_epub_and_checks_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            proposal = {"proposal_id": "one", "candidate_id": "paper", "sha256": "digest"}
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"source_pins": [{"candidate_id": "paper"}],
                                            "preview_ids": ["one"], "proposals": [proposal]}))
            epub = root / "paper.epub"
            epub.write_bytes(b"unneeded EPUB bytes when there are no accepted crops")
            frozen = root / "frozen.json"
            freeze = {
                "schema_version": 1, "scope": "source-preview", "policy_version": POLICY,
                "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
                "attestation": ATTESTATION, "reviewer_kind": "machine",
                "items": [{"proposal": proposal, "decision": "uncertain"}],
            }
            frozen.write_text(json.dumps(freeze))
            reports = root / "reports"
            args = [str(manifest), str(epub), "--output-dir", str(reports), "--frozen", str(frozen)]
            with redirect_stdout(StringIO()):
                self.assertFalse(main(args))
            report, = reports.glob("*.json")
            result = json.loads(report.read_bytes())
            self.assertEqual(result["status"], "uncovered")
            self.assertEqual(result["reviewer_kind"], "machine")
            freeze["items"][0]["proposal"] = {**proposal, "sha256": "mismatched"}
            frozen.write_text(json.dumps(freeze))
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                main(args)
