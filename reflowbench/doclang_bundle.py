"""Export, verify, and restore DocLang projections of frozen reviews."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from shutil import rmtree
import stat
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from . import layer_reference, semantic_reference
from .doclang_xml import project_with_index
from .semantic_reference import require, unique_object

STAGES = ("author", "blind", "decisions", "final")
READER_TASKS = tuple(Path("read5") / lane / "tasks.json"
                     for lane in ("guides", "paper", "posters"))
READER_LOCK = Path("read5/reader.lock.json")
FLOW_BREAKS = Path("read5/paper/flow-breaks.json")
REVIEW_LOCK = Path("recheck5/lock.json")


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def digest(data):
    return sha256(data).hexdigest()


def load_json(data):
    return json.loads(data, object_pairs_hook=unique_object)


def valid_pin(pin):
    return isinstance(pin, str) and re.fullmatch(r"[0-9a-f]{64}", pin) is not None


def safe_path(name):
    require(all(re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", part) and not part.endswith(".")
                for part in name.split("/")), f"unsafe bundle path {name!r}")
    return Path(name)


def frozen_paths(ids):
    paths = {Path(name) for name in ("ids", "seal.json", "freeze.json")}
    paths.update(Path(stage) / f"{doc}.json" for doc in ids for stage in STAGES)
    return paths


def read_frozen_archive(semantic_root, layers_root):
    ids = semantic_reference.load_cohort(semantic_root)
    archive = {}
    for label, root in (("semantic5", semantic_root), ("layers5", layers_root)):
        paths = frozen_paths(ids)
        if (root / "adjudication.md").is_file():
            paths.add(Path("adjudication.md"))
        for path in paths:
            archive[Path(label) / path] = (root / path).read_bytes()
    return ids, archive


def review_inputs(lock):
    """Select archived reference and decision files from the locked inputs."""
    for name, pin in lock["inputs"].items():
        path = Path(name)
        if path.parts[:2] in (("work", "layers5"), ("work", "semantic5")):
            yield safe_path(name).relative_to("work"), pin
        if (path.parts[:3] == ("work", "recheck5", "decision") and len(path.parts) == 4
                and path.suffix in (".json", ".md")):
            yield safe_path(name).relative_to("work"), pin


def add_reviews(archive, ids, review_root, review_pin, reader_root, reader_pin):
    lock = (review_root / "lock.json").read_bytes()
    require(digest(lock) == review_pin, "effective review lock digest differs")
    archive[REVIEW_LOCK] = lock
    for doc in ids:
        path = Path("effective") / f"{doc}.json"
        archive[Path("recheck5") / path] = (review_root / path).read_bytes()
    for path, _ in review_inputs(load_json(lock)):
        if path.parts[0] == "recheck5":
            archive[path] = (review_root / path.relative_to("recheck5")).read_bytes()
    if reader_root is not None:
        reader_lock = (reader_root / "reader.lock.json").read_bytes()
        require(digest(reader_lock) == reader_pin, "reader review lock digest differs")
        archive[READER_LOCK] = reader_lock
        for path in (FLOW_BREAKS, *READER_TASKS):
            archive[path] = (reader_root / path.relative_to("read5")).read_bytes()


def check_reviews(archive, ids):
    lock_bytes = archive[REVIEW_LOCK]
    lock = load_json(lock_bytes)
    require(lock["version"] == 1 and lock["effective_sha256"].keys() == set(ids),
            "effective review cohort or version differs")
    expected = {REVIEW_LOCK}
    for label in ("semantic5", "layers5"):
        expected.update(Path(label) / path for path in frozen_paths(ids))
        adjudication = Path(label) / "adjudication.md"
        if adjudication in archive:
            expected.add(adjudication)
    for path, pin in review_inputs(lock):
        require(digest(archive[path]) == pin, f"effective review input differs at {path}")
        if path.parts[0] == "recheck5":
            expected.add(path)
    graphs = {}
    for doc in ids:
        path = Path(f"{doc}.json")
        base = load_json(archive[Path("semantic5/final") / path])
        effective_path = Path("recheck5/effective") / path
        expected.add(effective_path)
        effective = archive[effective_path]
        require(digest(effective) == lock["effective_sha256"][doc], "effective graph digest differs")
        graph = load_json(effective)
        require(graph["id"] == base["id"] == doc
                and all(graph[key] == base[key] for key in ("pdf_sha256", "reference_sha256"))
                and sorted(node["id"] for node in graph["nodes"])
                == sorted(node["id"] for node in base["nodes"]), "effective graph identity differs")
        graphs[doc] = graph
    if READER_LOCK in archive:
        expected.update((READER_LOCK, FLOW_BREAKS, *READER_TASKS))
        reader = load_json(archive[READER_LOCK])
        breaks = archive[FLOW_BREAKS]
        require(reader["version"] == 2 and reader["element_lock_sha256"] == digest(lock_bytes)
                and reader["flow_break_review"]["sha256"] == digest(breaks),
                "reader flow break pins differ")
        tasks = {f"work/{path.as_posix()}": digest(archive[path]) for path in READER_TASKS}
        require(reader["task_files_sha256"] == tasks, "reader task file pins differ")
        for doc, row in load_json(breaks).items():
            require(row["effective_sha256"] == lock["effective_sha256"][doc]
                    and all(row[key] == graphs[doc][key] for key in ("pdf_sha256", "reference_sha256")),
                    "reader flow breaks reference differs")
    require(archive.keys() == expected, "archive files differ")


def archive_location(path):
    label, stage, *rest = path.parts
    if stage == "final":
        name = "semantic-graph.json" if label == "semantic5" else "reflow-rules.json"
        return Path("documents") / Path(rest[0]).stem / name
    if label == "recheck5" and stage == "effective":
        return Path("documents") / Path(rest[0]).stem / "effective-graph.json"
    return Path("archive") / path


def archive_path(path):
    if path.parts[0] == "archive" and len(path.parts) >= 3:
        return Path(*path.parts[1:])
    if len(path.parts) == 3 and path.parts[0] == "documents":
        label = {"semantic-graph.json": "semantic5", "reflow-rules.json": "layers5"}.get(path.name)
        if path.name == "effective-graph.json":
            return Path("recheck5/effective") / f"{path.parent.name}.json"
        if label:
            return Path(label) / "final" / f"{path.parent.name}.json"
    return None


def bundle_files(ids, archive):
    files = {archive_location(path): data for path, data in archive.items()}
    for doc in ids:
        final = Path("final") / f"{doc}.json"
        graph_bytes = archive[Path("semantic5") / final]
        rules = archive[Path("layers5") / final]
        effective = archive[Path("recheck5/effective") / final.name]
        graph = load_json(effective)
        xml, node_locations = project_with_index(graph)
        root = ET.fromstring(xml)
        excluded = {node["id"] for node in graph["nodes"] if node["kind"] == "exclude"}
        require(node_locations.keys() == {node["id"] for node in graph["nodes"]} - excluded,
                f"XML paths do not cover reviewed nodes for {doc}")
        require(all(root.find(path) is not None for path in node_locations.values()),
                f"XML path target missing for {doc}")
        node_locations.update(dict.fromkeys(excluded))
        directory = Path("documents") / doc
        files[directory / "ground-truth.dclg"] = xml
        files[directory / "verification.json"] = json_bytes({
            "version": 1,
            "id": doc,
            "node_locations": node_locations,
            "semantic_graph_sha256": digest(graph_bytes),
            "effective_graph_sha256": digest(effective),
            "ground_truth_sha256": digest(xml),
            "reflow_rules_sha256": digest(rules),
            "semantic_freeze_sha256": digest(archive[Path("semantic5/freeze.json")]),
            "layer_freeze_sha256": digest(archive[Path("layers5/freeze.json")]),
        })
    files[Path("manifest.json")] = json_bytes({
        "version": 1, "files": {path.as_posix(): digest(data) for path, data in files.items()},
    })
    return files


def read_tree(root, expected):
    """Reject unexpected entries, links and special files before reading data."""
    require(stat.S_ISDIR(root.lstat().st_mode), "bundle root must be a directory")
    directories = {parent for path in expected for parent in path.parents}

    def check(directory):
        for entry in (root / directory).iterdir():
            path = entry.relative_to(root)
            mode = entry.lstat().st_mode
            if path in directories and stat.S_ISDIR(mode):
                check(path)
                continue
            require(path in expected and stat.S_ISREG(mode), f"unexpected bundle entry {path}")
            data = entry.read_bytes()
            require(digest(data) == expected[path], f"bundle content differs at {path}")
            found[path] = data

    found = {}
    check(Path("."))
    require(found.keys() == expected.keys(), "bundle files missing")
    return found


def write_files(root, files):
    for path, data in files.items():
        destination = root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as stream:
            stream.write(data)


def materialize(destination, files):
    destination.mkdir()
    try:
        write_files(destination, files)
    except BaseException:
        rmtree(destination)
        raise


def read_bundle(bundle, manifest_sha256):
    manifest_path = bundle / "manifest.json"
    require(stat.S_ISDIR(bundle.lstat().st_mode), "bundle root must be a directory")
    require(stat.S_ISREG(manifest_path.lstat().st_mode), "bundle manifest must be a regular file")
    manifest = manifest_path.read_bytes()
    require(digest(manifest) == manifest_sha256, "bundle manifest digest differs")
    document = load_json(manifest)
    require(isinstance(document, dict) and document.keys() == {"version", "files"}
            and type(document["version"]) is int and document["version"] == 1,
            "unsupported bundle manifest")
    inventory = document["files"]
    require(isinstance(inventory, dict) and "manifest.json" not in inventory
            and all(valid_pin(pin) for pin in inventory.values()), "invalid bundle inventory")
    expected = {safe_path(path): pin for path, pin in inventory.items()}
    expected[Path("manifest.json")] = manifest_sha256
    return read_tree(bundle, expected)


def verified_archive(bundle, manifest_sha256):
    """Load a previously trusted export, checking its pins, reviews and XML projection."""
    actual = read_bundle(bundle, manifest_sha256)
    archive = {}
    for path, data in actual.items():
        target = archive_path(path)
        if target is not None:
            require(target not in archive, f"duplicate archive entry {target}")
            archive[target] = data
    ids = archive[Path("semantic5/ids")].decode().split()
    require(ids and len(set(ids)) == len(ids)
            and all(re.fullmatch(r"[a-z0-9][a-z0-9-]*", doc) for doc in ids),
            "cohort IDs")
    check_reviews(archive, ids)
    require(actual == bundle_files(ids, archive), "bundle projection differs")
    return ids, archive


def run(stage, semantic_root, layers_root, pdf_root, packs_root, bundle, output=None,
        manifest_sha256=None, review_root=None, review_lock_sha256=None,
        reader_root=None, reader_lock_sha256=None):
    if semantic_root is not None:
        ids, archive = read_frozen_archive(semantic_root, layers_root)
        add_reviews(archive, ids, review_root, review_lock_sha256, reader_root, reader_lock_sha256)
        check_reviews(archive, ids)
        expected = bundle_files(ids, archive)
        manifest_sha256 = digest(expected[Path("manifest.json")])
    if stage != "export":
        ids, archive = verified_archive(bundle, manifest_sha256)
    with TemporaryDirectory(prefix="doclang-review-") as temporary:
        roots = Path(temporary)
        write_files(roots, archive)
        layer_reference.verify_frozen(roots / "layers5", roots / "semantic5", pdf_root, packs_root)
    if stage == "export":
        materialize(bundle, expected)
    if stage == "restore":
        materialize(output, archive)
    return len(ids), manifest_sha256


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("export", "verify", "restore"))
    for name in ("pdf-root", "packs-root", "bundle"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--semantic-root", type=Path)
    parser.add_argument("--layers-root", type=Path)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--output", type=Path)
    for kind in ("review", "reader"):
        parser.add_argument(f"--{kind}-root", type=Path)
        parser.add_argument(f"--{kind}-lock-sha256")
    args = parser.parse_args(argv)
    if (args.stage == "restore") != (args.output is not None):
        parser.error("--output is required for restore and only valid for restore")
    has_roots = args.semantic_root is not None and args.layers_root is not None
    has_pin = args.manifest_sha256 is not None
    if (args.semantic_root is None) != (args.layers_root is None) or has_roots == has_pin:
        parser.error("supply both original roots or --manifest-sha256")
    if has_pin and (args.stage == "export" or not valid_pin(args.manifest_sha256)):
        parser.error("--manifest-sha256 requires verify or restore and a lowercase SHA256 digest")
    if has_roots != bool(args.review_root and args.review_lock_sha256):
        parser.error("original roots require --review-root and --review-lock-sha256")
    if (args.review_root is None) != (args.review_lock_sha256 is None):
        parser.error("supply both effective review arguments")
    if (args.reader_root is None) != (args.reader_lock_sha256 is None) or (has_pin and args.reader_root):
        parser.error("reader review arguments must be supplied together with the original roots")
    if any(pin is not None and not valid_pin(pin)
           for pin in (args.review_lock_sha256, args.reader_lock_sha256)):
        parser.error("review and reader locks require lowercase SHA256 digests")
    try:
        count, manifest_sha256 = run(args.stage, args.semantic_root, args.layers_root, args.pdf_root,
                    args.packs_root, args.bundle, args.output, args.manifest_sha256,
                    args.review_root, args.review_lock_sha256,
                    args.reader_root, args.reader_lock_sha256)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, ET.ParseError) as exc:
        parser.exit(1, f"DocLang bundle {args.stage} failed ({exc})\n")
    print(f"DocLang bundle {args.stage} completed for {count} documents")
    print(f"manifest SHA256 {manifest_sha256}")


if __name__ == "__main__":
    main()
