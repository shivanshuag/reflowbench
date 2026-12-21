import contextlib
from hashlib import sha256
import http.client
import io
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import Mock, patch

from reflowbench.catalog import coverage, fetch_pdf, load_catalog, main, _PublicHTTPSConnection


PDF = b"%PDF-1.7\nexample\n"
ROW = {
    "id": "a-candidate",
    "url": "https://example.org/paper.pdf",
    "sha256": sha256(PDF).hexdigest(),
    "title": "A Candidate",
    "publisher": "Example Press",
    "type": "paper",
    "languages": ["en", "ar"],
    "scripts": ["Latn", "Arab"],
    "direction": "mixed",
    "multilingual": True,
    "licence": "CC-BY-4.0",
    "provenance": "https://example.org/paper",
    "features": ["two-column"],
}


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def catalog(self, name, **fields):
        path = self.directory / name
        path.write_text(json.dumps(ROW | fields) + "\n", encoding="utf-8")
        return path

    def test_offline_coverage_across_catalogs(self):
        first = self.catalog("first.jsonl")
        second = self.catalog(
            "second.jsonl", id="another-candidate", publisher="Other Press",
            languages=["AR", "ar-EG"], scripts=["Arab"], multilingual=False,
            sha256="f" * 64, url="https://example.org/other.pdf",
            provenance="https://example.org/paper#page=10",
        )
        summary = coverage(load_catalog([first, second]))
        self.assertEqual(summary["all"]["languages"], {"en": 1, "ar": 2, "ar-eg": 1})
        self.assertEqual(summary["all"]["primary_languages"], {"en": 1, "ar": 2})
        self.assertEqual(summary["all"]["publishers"], {"Example Press": 1, "Other Press": 1})
        self.assertEqual(summary["multilingual"]["candidates"], 1)
        self.assertEqual(summary["multilingual"]["languages"], {"en": 1, "ar": 1})
        self.assertEqual(summary["multilingual"]["scripts"], {"Arab": 1, "Latn": 1})
        self.assertEqual(summary["single_language"]["candidates"], 1)
        self.assertEqual(summary["single_language"]["languages"], {"ar": 1, "ar-eg": 1})
        self.assertEqual(summary["single_language"]["primary_languages"], {"ar": 1})
        self.assertEqual(summary["single_language"]["scripts"], {"Arab": 1})
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(["validate", str(first), str(second)]), 0)
        self.assertEqual(json.loads(output.getvalue()), summary)

    def test_invalid_annotations_and_duplicate_id(self):
        for fields, message in (
            ({"id": "../candidate"}, "id"),
            ({"url": "http://example.org/a.pdf"}, "HTTPS"),
            ({"provenance": "https://name@example.org/"}, "credentials"),
            ({"licence": "CC-BY-NC-4.0"}, "redistribution licence"),
            ({"languages": ["en", "EN"]}, "unique regardless of case"),
            ({"multilingual": False}, "multilingual must match"),
            ({"reference": "reference.txt"}, "Additional properties"),
        ):
            with self.subTest(fields=fields):
                with self.assertRaisesRegex(ValueError, message):
                    load_catalog([self.catalog("invalid.jsonl", **fields)])
        with self.assertRaisesRegex(ValueError, "duplicate candidate SHA-256"):
            load_catalog([self.catalog("first.jsonl"), self.catalog("second.jsonl", id="second")])
        with self.assertRaisesRegex(ValueError, "duplicate candidate download URL"):
            load_catalog([
                self.catalog("first.jsonl"),
                self.catalog("second.jsonl", id="second", sha256="f" * 64),
            ])
        with self.assertRaisesRegex(ValueError, "duplicate candidate ID"):
            load_catalog([self.catalog("first.jsonl"), self.catalog("second.jsonl")])

    def test_fetch_verifies_bytes_and_reuses_existing_file(self):
        @contextlib.contextmanager
        def open_pdf(url, deadline):
            self.assertEqual(url, ROW["url"])
            with io.BytesIO(PDF) as response:
                response.getheader = lambda key, default=None: default
                yield response, Mock()

        with patch("reflowbench.catalog._open_pdf", open_pdf):
            result = fetch_pdf(ROW, self.directory, max_bytes=100, timeout=1)
        self.assertEqual(result.read_bytes(), PDF)
        with patch("reflowbench.catalog._open_pdf") as remote:
            self.assertEqual(fetch_pdf(ROW, self.directory, max_bytes=100, timeout=1), result)
            remote.assert_not_called()

    def test_fetch_handles_connection_closed_after_final_content_length_byte(self):
        @contextlib.contextmanager
        def open_pdf(url, deadline):
            client, server = socket.socketpair()
            with client, server:
                headers = (
                    "HTTP/1.1 200 OK\r\n"
                    "Connection: close\r\n"
                    f"Content-Length: {len(PDF)}\r\n\r\n"
                )
                server.sendall(headers.encode("ascii") + PDF)
                with http.client.HTTPResponse(client) as response:
                    response.begin()
                    # HTTPSConnection gives the response file ownership in this case.
                    client.close()
                    yield response, client
                    self.assertEqual(client.fileno(), -1)

        with patch("reflowbench.catalog._open_pdf", open_pdf):
            result = fetch_pdf(ROW, self.directory, max_bytes=100, timeout=1)
        self.assertEqual(result.read_bytes(), PDF)

    def test_bad_download_leaves_no_file(self):
        for data, limit, message in (
            (PDF, len(PDF) - 1, "exceeds"),
            (PDF + b"corrupt", 100, "SHA-256 mismatch"),
            (b"<!doctype html>", 100, "PDF header"),
        ):
            @contextlib.contextmanager
            def open_pdf(url, deadline):
                with io.BytesIO(data) as response:
                    response.getheader = lambda key, default=None: default
                    yield response, Mock()

            with self.subTest(message=message), patch("reflowbench.catalog._open_pdf", open_pdf):
                with self.assertRaisesRegex(ValueError, message):
                    fetch_pdf(ROW, self.directory, max_bytes=limit, timeout=1)
                self.assertEqual(list(self.directory.iterdir()), [])

    def test_private_resolution_rejected_before_connecting(self):
        local = [(2, 1, 6, "", ("127.0.0.1", 443))]
        with patch("reflowbench.catalog.socket.getaddrinfo", return_value=local):
            with self.assertRaisesRegex(ValueError, "public addresses"):
                _PublicHTTPSConnection("example.org", 0).connect()


if __name__ == "__main__":
    unittest.main()
