"""Validate public PDF candidate catalogs and retrieve checksum-pinned PDFs."""

import argparse
from collections import Counter
from contextlib import closing, contextmanager
from hashlib import sha256
import http.client
import ipaddress
import json
from pathlib import Path
import re
import socket
import ssl
import tempfile
import time
from urllib.parse import urljoin, urlsplit

from jsonschema import Draft202012Validator

from .registry import REDISTRIBUTABLE_LICENCES, SCHEMAS, _read_rows


DEFAULT_MAX_BYTES = 128 * 1024 * 1024
DEFAULT_TIMEOUT = 60
CHUNK_SIZE = 64 * 1024
MAX_REDIRECTS = 5
REQUIRED_FIELDS = (
    "id", "url", "sha256", "title", "publisher", "type", "languages",
    "scripts", "direction", "multilingual", "licence", "provenance", "features",
)


def _validator() -> Draft202012Validator:
    corpus = json.loads((SCHEMAS / "corpus.schema.json").read_text(encoding="utf-8"))
    properties = {
        key: corpus["properties"][key]
        for key in REQUIRED_FIELDS
        if key in corpus["properties"]
    }
    properties.update({
        "id": {"type": "string", "pattern": r"^[a-z0-9]+(?:-[a-z0-9]+)*\Z", "maxLength": 128},
        "sha256": {"type": "string", "pattern": r"^[0-9a-f]{64}\Z"},
        "url": {"type": "string"},
        "provenance": {"type": "string"},
        "title": {"$ref": "#/$defs/text"},
        "direction": {"enum": ["ltr", "rtl", "mixed"]},
    })
    return Draft202012Validator({
        "type": "object",
        "required": REQUIRED_FIELDS,
        "additionalProperties": False,
        "properties": properties,
        "$defs": corpus["$defs"],
    })


def _https_url(url: str, *, allow_fragment: bool = False):
    if not url.isascii() or any(
        char.isspace() or ord(char) < 32 or ord(char) == 127 or char == "\\"
        for char in url
    ):
        raise ValueError("URL must use ASCII with non-ASCII characters percent-encoded")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
    ):
        raise ValueError("expected an HTTPS URL on port 443 without credentials")
    if not allow_fragment and "#" in url:
        raise ValueError("download URL must omit fragments")
    return parsed


def load_catalog(paths: list[Path]) -> list[dict]:
    """Read candidate rows without contacting remote hosts."""
    validator = _validator()
    rows = []
    seen = {field: set() for field in ("id", "sha256", "url")}
    for path in paths:
        for lineno, row in _read_rows(path):
            try:
                error = next(validator.iter_errors(row), None)
                if error:
                    raise ValueError(f"{error.json_path}: {error.message}")
                for field, values in seen.items():
                    if row[field] in values:
                        label = {"id": "ID", "sha256": "SHA-256", "url": "download URL"}[field]
                        raise ValueError(f"duplicate candidate {label} {row[field]!r}")
                if row["licence"] not in REDISTRIBUTABLE_LICENCES:
                    raise ValueError(f"unrecognized redistribution licence {row['licence']!r}")
                for field in ("url", "provenance"):
                    try:
                        _https_url(row[field], allow_fragment=field == "provenance")
                    except ValueError as error:
                        raise ValueError(f"{field}: {error}") from error
                tags = {tag.lower() for tag in row["languages"]}
                if len(tags) != len(row["languages"]):
                    raise ValueError("language tags must be unique regardless of case")
                languages = {tag.split("-", 1)[0] for tag in tags}
                if row["multilingual"] != (len(languages) > 1):
                    raise ValueError("multilingual must match the number of primary language subtags")
            except ValueError as error:
                raise ValueError(f"{path}:{lineno}: {error}") from error
            for field, values in seen.items():
                values.add(row[field])
            rows.append(row)
    if not rows:
        raise ValueError("candidate catalog has no rows")
    return rows


def coverage(rows: list[dict]) -> dict:
    """Count candidates by coverage annotations and publisher."""
    def counts(subset):
        result = {"candidates": len(subset)}
        for key in ("languages", "scripts", "features"):
            result[key] = dict(Counter(
                value.lower() if key == "languages" else value
                for row in subset for value in row[key]
            ))
        result["primary_languages"] = dict(Counter(
            language
            for row in subset
            for language in {tag.lower().split("-", 1)[0] for tag in row["languages"]}
        ))
        for key in ("direction", "type", "licence", "publisher"):
            result[f"{key}s"] = dict(Counter(row[key] for row in subset))
        return result

    return {
        "all": counts(rows),
        "multilingual": counts([row for row in rows if row["multilingual"]]),
        "single_language": counts([row for row in rows if not row["multilingual"]]),
    }


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("PDF retrieval timed out")
    return remaining


class _PublicHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, hostname: str, deadline: float):
        self.deadline = deadline
        self.tls_context = ssl.create_default_context()
        super().__init__(hostname, port=443, context=self.tls_context)

    def connect(self):
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        for _, _, _, _, address in addresses:
            ip = ipaddress.ip_address(address[0])
            if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
                ip = ip.ipv4_mapped
            if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_link_local:
                raise ValueError(f"download host must resolve only to public addresses: {self.host}")
        last_error = None
        for family, kind, protocol, _, address in addresses:
            raw = socket.socket(family, kind, protocol)
            try:
                raw.settimeout(_remaining(self.deadline))
                raw.connect(address)
                raw.settimeout(_remaining(self.deadline))
                self.sock = self.tls_context.wrap_socket(raw, server_hostname=self.host)
                return
            except OSError as error:
                raw.close()
                last_error = error
        raise OSError(f"cannot connect to {self.host}: {last_error}")


@contextmanager
def _open_pdf(url: str, deadline: float):
    for _ in range(MAX_REDIRECTS + 1):
        parsed = _https_url(url)
        target = parsed.path or "/"
        if parsed.query:
            target += f"?{parsed.query}"
        with closing(_PublicHTTPSConnection(parsed.hostname, deadline)) as connection:
            connection.connect()
            connection.sock.settimeout(_remaining(deadline))
            connection.request("GET", target, headers={
                "Accept": "application/pdf, application/octet-stream",
                "Accept-Encoding": "identity",
                "User-Agent": "ReflowBench",
            })
            sock = connection.sock
            sock.settimeout(_remaining(deadline))
            with connection.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader("Location")
                    if not location:
                        raise ValueError("redirect without Location")
                    url = urljoin(url, location)
                    continue
                if response.status != 200:
                    raise ValueError(f"download returned HTTP {response.status}")
                yield response, sock
                return
    raise ValueError("too many HTTPS redirects")


def _copy_pdf(source, target, max_bytes: int, *, before_read=lambda: None) -> str:
    digest = sha256()
    size = 0
    prefix = b""
    while True:
        before_read()
        chunk = source.read1(min(CHUNK_SIZE, max_bytes + 1 - size))
        if not chunk:
            break
        size += len(chunk)
        if size > max_bytes:
            raise ValueError(f"PDF exceeds {max_bytes} bytes")
        if len(prefix) < 5:
            prefix = (prefix + chunk)[:5]
        digest.update(chunk)
        if target is not None:
            target.write(chunk)
    if prefix != b"%PDF-":
        raise ValueError("download does not begin with a PDF header")
    return digest.hexdigest()


def fetch_pdf(row: dict, directory: Path, *, max_bytes: int, timeout: int) -> Path:
    destination = directory / f"{row['id']}.pdf"
    if destination.is_symlink():
        raise ValueError(f"refusing to use symlink {destination}")
    if destination.exists():
        if not destination.is_file():
            raise ValueError(f"expected a regular file at {destination}")
        with destination.open("rb") as existing:
            if _copy_pdf(existing, None, max_bytes) == row["sha256"]:
                return destination
        raise ValueError(f"SHA-256 mismatch for existing file {destination}")
    deadline = time.monotonic() + timeout
    with _open_pdf(row["url"], deadline) as (response, sock):
        length = response.getheader("Content-Length")
        if length is not None and (not length.isdecimal() or int(length) > max_bytes):
            raise ValueError(f"invalid Content-Length or PDF exceeds {max_bytes} bytes")
        if response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("unexpected Content-Encoding for PDF")

        def set_read_timeout():
            # HTTPResponse can release the socket as soon as it reads the last byte.
            if sock.fileno() != -1:
                sock.settimeout(_remaining(deadline))

        with tempfile.NamedTemporaryFile(dir=directory) as temporary:
            digest = _copy_pdf(response, temporary, max_bytes, before_read=set_read_timeout)
            if digest != row["sha256"]:
                raise ValueError("SHA-256 mismatch for downloaded PDF")
            temporary.flush()
            destination.hardlink_to(temporary.name)
    return destination


def _positive_integer(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate metadata and print coverage offline")
    validate.add_argument("catalogs", type=Path, nargs="+")
    fetch = commands.add_parser("fetch", help="download and verify candidate PDFs")
    fetch.add_argument("catalogs", type=Path, nargs="+")
    fetch.add_argument("--out", type=Path, required=True)
    fetch.add_argument("--id", dest="ids", action="append", help="select a candidate, repeatable")
    fetch.add_argument("--max-bytes", type=_positive_integer, default=DEFAULT_MAX_BYTES)
    fetch.add_argument("--timeout", type=_positive_integer, default=DEFAULT_TIMEOUT)
    args = parser.parse_args(argv)
    candidate = None
    try:
        rows = load_catalog(args.catalogs)
        if args.command == "validate":
            print(json.dumps(coverage(rows), indent=2, sort_keys=True))
        else:
            if args.ids:
                ids = set(args.ids)
                unknown = ids - {row["id"] for row in rows}
                if unknown:
                    raise ValueError(f"unknown candidate IDs: {', '.join(sorted(unknown))}")
                rows = [row for row in rows if row["id"] in ids]
            directory = args.out / "pdfs"
            if directory.is_symlink():
                raise ValueError(f"refusing to use symlink {directory}")
            directory.mkdir(parents=True, exist_ok=True)
            for row in rows:
                candidate = row["id"]
                print(fetch_pdf(row, directory, max_bytes=args.max_bytes, timeout=args.timeout))
    except (OSError, ValueError, http.client.HTTPException) as error:
        prefix = f"{candidate}: " if candidate is not None else ""
        parser.exit(2, f"{prefix}{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
