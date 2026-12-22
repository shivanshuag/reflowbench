"""Measure Chromium-rendered EPUB spine geometry and accessibility metadata."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import posixpath
import re
import subprocess
from threading import Thread
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from scripts.reviewed_comparison import write_new
from scripts.semantic_pilot import TOOLS, bind_output, checked_json, matrix_documents

CSP = (
    "sandbox allow-same-origin; default-src 'none'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self' data:; base-uri 'none'; form-action 'none'"
)
MIME_TYPES = {
    ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".gif": "image/gif", ".woff": "font/woff", ".woff2": "font/woff2",
    ".ttf": "font/ttf", ".otf": "font/otf", ".avif": "image/avif",
}


def package(archive):
    infos = archive.infolist()
    if len(infos) > 10_000 or sum(info.file_size for info in infos) > 256 * 1024**2:
        raise ValueError("EPUB exceeds probe archive limits")
    members = set()
    for info in infos:
        if info.is_dir():
            continue
        name = info.filename
        if (name in members or name.startswith("/") or "\\" in name
                or any(part in ("", ".", "..") for part in name.split("/"))):
            raise ValueError("Unsafe or duplicate EPUB archive path")
        members.add(name)
    container = ET.fromstring(archive.read("META-INF/container.xml"))
    opf = container.find(".//{*}rootfile").attrib["full-path"]
    root = ET.fromstring(archive.read(opf))
    manifest = {item.attrib["id"]: item.attrib for item in root.findall("./{*}manifest/{*}item")}
    spine = []
    for ref in root.findall("./{*}spine/{*}itemref"):
        item = manifest[ref.attrib["idref"]]
        url = urlsplit(item["href"])
        target = posixpath.normpath(posixpath.join(posixpath.dirname(opf), unquote(url.path)))
        if url.scheme or url.netloc or target not in members:
            raise ValueError("Unavailable or external EPUB spine item")
        mime = item["media-type"]
        if mime not in ("application/xhtml+xml", "text/html", "image/svg+xml"):
            raise ValueError("Unsupported EPUB spine media type")
        spine.append((target, mime))
    return members, spine


def render(paths, chrome, proof=None, *, attribute_text_overflow=False):
    with ExitStack() as stack:
        books = []
        for path in paths:
            archive = stack.enter_context(ZipFile(path))
            members, spine = package(archive)
            books.append((archive, members, dict(spine), spine))

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                match = re.fullmatch(r"/([0-9]+)/(.+)", urlsplit(self.path).path)
                if not match or int(match[1]) >= len(books):
                    self.send_error(404)
                    return
                archive, members, chapters, _ = books[int(match[1])]
                name = unquote(match[2])
                mime = chapters.get(name) or MIME_TYPES.get(Path(name).suffix.lower())
                if name not in members or mime is None:
                    self.send_error(404)
                    return
                if self.headers.get("Sec-Fetch-Dest") == "document" and name not in chapters:
                    self.send_error(404)
                    return
                data = archive.read(name)
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Security-Policy", CSP)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), Handler))
        origin = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stack.callback(thread.join)
        stack.callback(server.shutdown)
        config = {
            "origin": origin,
            "books": [[f"{origin}/{index}/{quote(name)}" for name, _ in spine]
                      for index, (_, _, _, spine) in enumerate(books)],
            "chrome": chrome,
            "proof": str(proof.resolve()) if proof else None,
        }
        if proof:
            proof.mkdir(parents=True, exist_ok=True)
        if attribute_text_overflow:
            config["attributeTextOverflow"] = True
        result = subprocess.run(
            ["node", str(Path(__file__).with_suffix(".mjs"))], input=json.dumps(config),
            check=False, capture_output=True, text=True, timeout=1800,
        )
        if result.returncode:
            raise RuntimeError(result.stderr.strip())
        return json.loads(result.stdout)


def run(args):
    matrix, matrix_hash = matrix_documents(args.matrix)
    ids_bytes = args.ids.read_bytes()
    ids = ids_bytes.decode().split()
    if len(ids) != 5 or len(set(ids)) != 5 or set(ids) - matrix.keys():
        raise ValueError("Expected five distinct matrix document IDs")
    freeze = checked_json(args.freeze, args.freeze_sha256, "Reference freeze")
    if set(freeze["documents"]) != set(ids):
        raise ValueError("Cohort IDs differ from the reference freeze")
    rows, paths, pending = [], [], []
    for identifier in ids:
        source = matrix[identifier]["source_sha256"]
        pins = freeze["documents"][identifier]
        if pins["pdf_sha256"] != source["pdf"]:
            raise ValueError(f"Matrix source pins differ for {identifier}")
        tools = {}
        for name in TOOLS:
            expected = matrix[identifier]["tools"][name]["artifact"]
            epub, artifact = bind_output(args.runs / name, identifier, expected)
            row = tools[name] = {"artifact": artifact}
            if epub is None:
                row["render_status"] = "refused"
            else:
                row["render_status"] = "rendered"
                paths.append(epub)
                pending.append(row)
        rows.append({"id": identifier, "tools": tools})
    result = render(paths, args.chrome, args.proof, attribute_text_overflow=args.attribute_text_overflow)
    for row, observation in zip(pending, result["books"], strict=True):
        row["observations"] = observation
    for row in rows:
        for name, tool in row["tools"].items():
            bind_output(args.runs / name, row["id"], tool["artifact"])
    checked_json(args.freeze, args.freeze_sha256, "Reference freeze")
    write_new(args.out, {
        "version": 1, "official": False, "matrix_sha256": matrix_hash,
        "ids_sha256": sha256(ids_bytes).hexdigest(), "browser": result["browser"],
        "freeze_sha256": args.freeze_sha256,
        "documents": rows,
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, default=Path("docs/matrix50.json"))
    parser.add_argument("--ids", type=Path, default=Path("work/layers5/ids"))
    parser.add_argument("--freeze", type=Path, default=Path("work/layers5/freeze.json"))
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--runs", type=Path, default=Path("work/pilot50"))
    parser.add_argument("--chrome", default="google-chrome")
    parser.add_argument("--proof", type=Path)
    parser.add_argument("--attribute-text-overflow", action="store_true",
                        help="Count out-of-viewport text runs by element category")
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args())
