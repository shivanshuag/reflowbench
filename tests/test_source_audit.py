import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
STATUSES = {"retrieved", "linked", "unresolved", "unavailable"}
KINDS = {"jats", "xml", "html", "tex", "odt", "docx", "epub", "other", "none"}
FIELDS = {"id", "pdf_sha256", "status", "kind", "url", "evidence", "checked"}
SIGNING_KEYS = {"access_token", "auth", "expires", "key-pair-id", "policy",
                "sig", "signature", "token", "x-goog-signature"}


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class SourceAuditTests(unittest.TestCase):
    def test_oecd_http_failure_does_not_claim_retrieval(self):
        script = CORPUS.parent / "scripts" / "audit_book_sources.py"
        audit = runpy.run_path(str(script))["audit"]
        row = next(row for row in read_jsonl(CORPUS / "catalog" / "civic.jsonl")
                   if row["id"] == "civic-oecd-green")
        with patch.dict(audit.__globals__, {"fetch": lambda *_: ("", b"")}):
            self.assertEqual(audit(row)["status"], "unavailable")

    def test_public_source_inventories(self):
        catalogs = sorted((CORPUS / "catalog").glob("*.jsonl"))
        self.assertEqual(len(catalogs), 7)
        self.assertEqual(
            [path.name for path in catalogs],
            sorted(path.name for path in (CORPUS / "sources").glob("*.jsonl")),
        )
        for catalog in catalogs:
            with self.subTest(catalog=catalog.name):
                records = read_jsonl(catalog)
                inventory = read_jsonl(CORPUS / "sources" / catalog.name)
                self.assertEqual(
                    [(record["id"], record["sha256"]) for record in records],
                    [(row["id"], row["pdf_sha256"]) for row in inventory],
                )
                for row in inventory:
                    with self.subTest(id=row["id"]):
                        self.assertEqual(set(row), FIELDS)
                        self.assertIn(row["status"], STATUSES)
                        self.assertIn(row["kind"], KINDS)
                        self.assertIsInstance(row["evidence"], str)
                        self.assertTrue(row["evidence"].strip())
                        self.assertIsInstance(row["checked"], list)
                        self.assertTrue(row["checked"])
                        if row["status"] in {"retrieved", "linked"}:
                            self.assertNotEqual(row["kind"], "none")
                            self.assertIn(row["url"], row["checked"])
                        else:
                            self.assertEqual(row["kind"], "none")
                            self.assertIsNone(row["url"])
                        for url in row["checked"]:
                            self.assertIsInstance(url, str)
                            parts = urlsplit(url)
                            self.assertEqual(parts.scheme, "https")
                            self.assertTrue(parts.hostname)
                            self.assertIsNone(parts.username)
                            self.assertIsNone(parts.password)
                            self.assertNotIn(parts.hostname, {"localhost", "127.0.0.1", "::1"})
                            for key, _ in parse_qsl(parts.query, keep_blank_values=True):
                                self.assertNotIn(key.lower(), SIGNING_KEYS)
                                self.assertFalse(key.lower().startswith(("x-amz-", "x-goog-")))


if __name__ == "__main__":
    unittest.main()
