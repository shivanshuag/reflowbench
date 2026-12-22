"""Synthetic browser controls for the rendered EPUB probe."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from shutil import which
import subprocess
import tempfile
from threading import Thread
import unittest
from urllib.parse import quote
from zipfile import ZipFile

from scripts.render_probe import package, render


def fixture(path, body, styles=""):
    with ZipFile(path, "w") as archive:
        archive.writestr("META-INF/container.xml", '<container><rootfile full-path="book.opf"/></container>')
        archive.writestr("book.opf", """<package><manifest>
            <item id="c" href="chapter.xhtml" media-type="application/xhtml+xml"/>
            </manifest><spine><itemref idref="c"/></spine></package>""")
        archive.writestr("packaged.css", styles)
        archive.writestr("chapter.xhtml", """<html xmlns="http://www.w3.org/1999/xhtml" lang="en" dir="ltr">
            <head><title>Synthetic chapter</title><link rel="stylesheet" href="packaged.css"/></head>
            <body>""" + body + "</body></html>")


class RenderProbeTests(unittest.TestCase):
    def test_unsafe_member_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "unsafe.epub"
            fixture(path, "")
            with ZipFile(path, "a") as archive:
                archive.writestr("../escape", "unused")
            with ZipFile(path) as archive, self.assertRaisesRegex(ValueError, "Unsafe"):
                package(archive)

    @unittest.skipUnless(which("node"), "Node is required to test the startup setting")
    def test_chromium_startup_timeout_override_without_browser(self):
        probe = Path(__file__).resolve().parents[1] / "scripts" / "render_probe.mjs"
        setting = "REFLOWBENCH_CHROME_STARTUP_SECONDS"
        config = json.dumps({"origin": "http://127.0.0.1:12345", "books": [], "chrome": "unused"})
        # Simulate a child that never publishes a DevTools port.
        stub = "data:text/javascript," + quote("""
            import childProcess from 'node:child_process';
            import { EventEmitter } from 'node:events';
            import { syncBuiltinESMExports } from 'node:module';
            childProcess.spawn = () => new EventEmitter();
            syncBuiltinESMExports();
        """)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for value in ("", "0", "301", "+3", "1.5", "1e2", "1\n"):
                with self.subTest(value=value):
                    result = subprocess.run(
                        ["node", str(probe)], input=config, capture_output=True, text=True, timeout=5,
                        env={**os.environ, setting: value, "TMPDIR": str(root / "missing")},
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f"{setting} must be a whole decimal number from 1 to 300", result.stderr)
            result = subprocess.run(
                ["node", "--import", stub, str(probe)], input=config, capture_output=True, text=True,
                timeout=5, env={**os.environ, setting: "1", "TMPDIR": str(root)},
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("sandboxed startup timed out after 1 second", result.stderr)
            self.assertEqual(list(root.glob("rb-render-*")), [])
            result = subprocess.run(
                ["node", str(probe)], input=config, capture_output=True, text=True, timeout=5,
                env={**os.environ, setting: "300", "TMPDIR": str(root / "missing")},
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("mkdtemp", result.stderr)
            self.assertNotIn(f"{setting} must be", result.stderr)

    @unittest.skipUnless(os.environ.get("REFLOWBENCH_BROWSER_TESTS"), "opt-in Chromium control")
    def test_browser_reports_launch_errors_and_cleans_the_profile(self):
        probe = Path(__file__).resolve().parents[1] / "scripts" / "render_probe.mjs"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for executable, message in ((root / "missing-browser", "could not launch (ENOENT)"),
                                        (Path("/bin/false"), "exited during sandboxed startup (exit code 1)")):
                with self.subTest(message=message):
                    result = subprocess.run(
                        ["node", str(probe)],
                        input=json.dumps({"origin": "http://127.0.0.1:12345", "books": [],
                                          "chrome": str(executable)}),
                        env={**os.environ, "TMPDIR": directory}, capture_output=True, text=True, timeout=10,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(message, result.stderr)
                    self.assertNotIn(str(executable), result.stderr)
                    self.assertEqual(list(root.glob("rb-render-*")), [])

    @unittest.skipUnless(os.environ.get("REFLOWBENCH_BROWSER_TESTS"), "opt-in Chromium control")
    def test_browser_asset_isolation(self):
        hits = []

        class OutsideHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_error(404)

        with tempfile.TemporaryDirectory() as directory, ThreadingHTTPServer(
            ("127.0.0.1", 0), OutsideHandler
        ) as outside:
            thread = Thread(target=outside.serve_forever, daemon=True)
            thread.start()
            try:
                origin = f"http://127.0.0.1:{outside.server_port}"
                path = Path(directory) / "isolation.epub"
                image = Path(directory) / "outside.svg"
                image.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"/>')
                fixture(path, f"""
                    <p>Text remains</p>
                    <img src="inside.svg" alt="Packaged test image"/>
                    <img src="{image.as_uri()}" alt="Local filesystem URL"/>
                    <img src="{origin}/image.svg" alt="External URL"/>
                    <iframe src="{origin}/frame"></iframe>
                    <script src="{origin}/script.js"></script>
                    <script>document.body.remove();</script>""",
                    f'@import url("{origin}/remote.css"); p {{font-size: 15px}}')
                with ZipFile(path, "a") as archive:
                    archive.writestr("inside.svg", image.read_bytes())
                states = render([path], "google-chrome")["books"][0]
            finally:
                outside.shutdown()
                thread.join()
        self.assertEqual(hits, [])
        for state in states:
            counts = state["counts"]
            self.assertEqual(counts["visible_images"], 3)
            self.assertEqual(counts["broken_images"], 2)
            self.assertEqual(counts["rendered_text_runs"], 1)

    @unittest.skipUnless(os.environ.get("REFLOWBENCH_BROWSER_TESTS"), "opt-in Chromium control")
    def test_browser_controls(self):
        with tempfile.TemporaryDirectory() as directory:
            positive = Path(directory) / "positive.epub"
            damaged = Path(directory) / "damaged.epub"
            fixture(positive, """<h1>Heading</h1><p>Text that flows across both reader widths.</p>
                <div class="scroll"><p class="wide">Locally scrollable material</p></div>
                <a href="#unique" id="unique">Named link</a><button>Named control</button>""",
                ".scroll {width: 150px; overflow: auto} .wide {width: 900px; text-align: right}")
            fixture(damaged, """<h1>Heading</h1><h3>Skipped heading level</h3>
                <p class="tiny">Tiny text</p>
                <div class="clip"><p class="wide">Clipped material</p></div>
                <p class="wide">Viewport overflow</p><img src="missing.png"/>
                <button/><a href="#target" id="target"></a>
                <script>document.body.replaceChildren();</script>""",
                ".tiny {font-size: 6px} .clip {width: 150px; overflow: hidden}"
                " .wide {width: 900px; text-align: right}")
            good, bad = render([positive, damaged], "google-chrome")["books"]

        for state in good:
            counts = state["counts"]
            self.assertEqual(counts["viewport_overflow_chapters"], 0)
            self.assertEqual(counts["text_runs_clipped"], 0)
            self.assertEqual(counts["text_runs_local_scroll"], 1)
            self.assertEqual(counts["text_runs_outside_viewport"], 0)
            self.assertEqual(counts["ax_links_unnamed"], 0)
            self.assertEqual(counts["ax_controls_unnamed"], 0)
            self.assertEqual(counts["viewport_width_mismatch_chapters"], 0)
        for state in bad:
            counts = state["counts"]
            for key in ("viewport_overflow_chapters", "text_runs_clipped", "text_runs_outside_viewport",
                        "broken_images", "images_missing_alt", "ax_controls_unnamed", "heading_level_jumps"):
                self.assertGreater(counts[key], 0, key)
            self.assertEqual(counts["text_runs_local_scroll"], 0)
        for states in (good, bad):
            for state in states:
                if state["font_scale"] == 2:
                    counts = state["counts"]
                    self.assertGreater(counts["requested_scale_text_runs"], 0)
                    self.assertEqual(counts["applied_scale_text_runs"], counts["requested_scale_text_runs"])
        self.assertGreater(bad[0]["counts"]["text_runs_under_12_css_px"], 0)
        self.assertEqual(bad[1]["counts"]["text_runs_under_12_css_px"], 0)

    @unittest.skipUnless(os.environ.get("REFLOWBENCH_BROWSER_TESTS"), "opt-in Chromium control")
    def test_browser_attributes_only_outside_runs_to_fixed_categories(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "categories.epub"
            fixture(path, """
                <p>Inside viewport</p>
                <div class="local"><p class="outside">Local scroll only</p></div>
                <div class="outside">
                    <h2><span>https://example.invalid/heading</span></h2>
                    <p><a href="#hidden-target"><span>Link label</span></a></p>
                    <p><a href="#hidden-target">https://example.invalid/linked</a></p>
                    <p>See www.example.invalid/plain for details</p>
                    <table><tr><td><span>Table cell</span></td></tr></table>
                    <pre><span>Code listing</span></pre>
                    <math xmlns="http://www.w3.org/1998/Math/MathML"><mi>x</mi></math>
                    <figure><figcaption>Caption text</figcaption></figure>
                    <ul><li><span>List entry</span></li></ul>
                    <p id="hidden-target">Ordinary text</p>
                </div>""",
                ".outside { position: relative; left: 850px; }"
                ".local { overflow-x: auto; width: 100px; }")
            default, = render([path], "google-chrome")["books"]
            attributed, = render([path], "google-chrome", attribute_text_overflow=True)["books"]

        for plain, detailed in zip(default, attributed, strict=True):
            self.assertNotIn("text_overflow_categories", plain)
            self.assertEqual(plain["counts"], detailed["counts"])
            categories = detailed["text_overflow_categories"]
            self.assertEqual(categories, {"heading": 1, "link": 1, "url": 2, "table": 1,
                                          "code": 1, "math": 1, "caption": 1, "list_item": 1,
                                          "svg_text": 0, "ordinary_text": 1})
            self.assertEqual(sum(categories.values()), detailed["counts"]["text_runs_outside_viewport"])
            self.assertEqual(detailed["counts"]["text_runs_local_scroll"], 1)


if __name__ == "__main__":
    unittest.main()
