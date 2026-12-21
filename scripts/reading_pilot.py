"""Seal private reader observations and replay the four-column reading pilot."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from reflowbench import element_review
from scripts.effective_pilot import LOCK_PIN, TOOLS
from scripts.layer_pilot import MATRIX_PIN
from scripts.matrix_run import artifact, ledger
from scripts.semantic_pilot import checked_json, matrix_documents

FRESH_MATRIX_PIN = "1220789b24282bcd85e05596aa942a0cf5d3bdd504da864490df7b88cf6dace8"
RENDER_PIN = "a2873b1fa564c4c35c72c66d7355cdeca0443af0cf0f26cb1294e06fcb703d58"
TASK_FILES = tuple(f"work/read5/{lane}/tasks.json" for lane in ("guides", "posters", "paper"))
BREAK_FILE = "work/read5/paper/flow-breaks.json"
COLUMNS = ("text", "flow", "reader_checks", "screen_fit")
COUNTS = ("expected", "passed", "failed", "unknown")
STATES = {"pass": "passed", "fail": "failed", "unknown": "unknown"}
SETTINGS = {(width, scale, 900) for width in (360, 800) for scale in (1, 2)}
GEOMETRY_ISSUES = ("viewport_overflow_chapters", "viewport_width_mismatch_chapters",
                   "text_runs_clipped", "images_clipped", "broken_images",
                   "text_runs_outside_viewport", "images_outside_viewport")
GEOMETRY_COUNTS = (*GEOMETRY_ISSUES, "chapters", "visible_images", "rendered_text_runs",
                   "requested_scale_text_runs", "applied_scale_text_runs")
require = element_review.require


def counts(values, *diagnostics):
    fields = (*COUNTS, *diagnostics)
    require(all(type(values[key]) is int and values[key] >= 0 for key in fields),
            "Invalid reading column counts")
    require(values["expected"] == sum(values[key] for key in COUNTS[1:]),
            "Reading column outcomes must partition the expected count")
    return {key: values[key] for key in fields}


def index_tasks(rows, artifacts):
    tasks = {doc: [] for doc in artifacts}
    seen = set()
    for row in rows:
        require(set(row) == {"doc", "id", "task", "source", "expected", "tools"},
                "Invalid reader task fields")
        doc, identifier = row["doc"], row["id"]
        require(doc in artifacts and all(isinstance(row[key], str) and row[key].strip()
                for key in ("id", "task", "source", "expected")), "Incomplete reader task")
        require((doc, identifier) not in seen, "Duplicate reader task")
        seen.add((doc, identifier))
        require(set(row["tools"]) == set(TOOLS), "Incomplete reader task tool cohort")
        for tool, result in row["tools"].items():
            require(set(result) == {"status", "reason"} and isinstance(result["reason"], str)
                    and result["reason"].strip(), "Missing reader task rationale")
            allowed = {"refused"} if artifacts[doc][tool]["status"] == "refused" else STATES
            require(result["status"] in allowed, "Reader task status conflicts with the artifact")
        tasks[doc].append(row)
    require(all(tasks.values()), "Missing reader tasks for a document")
    return tasks


def score_tasks(rows, tool):
    tally = Counter(STATES[row["tools"][tool]["status"]] for row in rows)
    return counts({"expected": len(rows), **{key: tally[key] for key in COUNTS[1:]}})


def screen_fit(observations):
    settings = set()
    passed = 0
    for row in observations:
        setting = (row["width_css_px"], row["font_scale"], row["height_css_px"])
        require(setting in SETTINGS and setting not in settings
                and all(type(value) is int for value in setting), "Unexpected screen setting")
        settings.add(setting)
        scale = setting[1]
        values = row["counts"]
        require(all(type(values[key]) is int and values[key] >= 0 for key in GEOMETRY_COUNTS),
                "Invalid screen-fit evidence")
        text = values["rendered_text_runs"]
        requested, applied = values["requested_scale_text_runs"], values["applied_scale_text_runs"]
        require(applied <= requested <= text and (scale == 2 or applied == requested == 0),
                "Invalid screen-fit scaling counts")
        # The render probe clips bounds to local scroll containers before counting outside runs.
        scaled = scale == 1 or requested == applied == text
        passed += bool(values["chapters"] and (text or values["visible_images"])
                       and scaled
                       and not any(values[key] for key in GEOMETRY_ISSUES))
    require(settings == SETTINGS, "Incomplete screen-fit evidence")
    return counts(dict(expected=len(settings), passed=passed, failed=len(settings) - passed, unknown=0))


def verify_inputs(root):
    work, docs = root / "work", root / "docs"
    runs, review = work / "rerun5", work / "recheck5"
    reviewed = element_review.review_elements(
        root, lock_sha256=LOCK_PIN, write_effective=False)["documents"]
    review_lock = element_review.load(review / "lock.json")
    layer_path = work / "layers5"
    layer_pins = element_review.load(layer_path / "freeze.json")["documents"]
    matrix, matrix_hash = matrix_documents(runs / "matrix.json")
    original, original_hash = matrix_documents(docs / "matrix50.json")
    require(matrix_hash == FRESH_MATRIX_PIN and original_hash == MATRIX_PIN
            and matrix.keys() == reviewed.keys(), "Reading pilot matrix or cohort differs")
    metadata = element_review.load(runs / "matrix.json")["tools"]
    render = checked_json(docs / "fresh-render5.json", RENDER_PIN, "Fresh rendering evidence")
    require(render["matrix_sha256"] == matrix_hash
            and render["freeze_sha256"] == element_review.digest(layer_path / "freeze.json")
            and render["ids_sha256"] == element_review.digest(layer_path / "ids"),
            "Reading pilot rendering pins differ")
    render_rows = {row["id"]: row["tools"] for row in render["documents"]}
    require(render_rows.keys() == matrix.keys() and len(render_rows) == len(render["documents"])
            and set(metadata) == set(TOOLS), "Incomplete reading pilot render or tool cohort")
    records = [{"id": doc, "sha256": row["source_sha256"]} for doc, row in matrix.items()]
    ledgers = {}
    for tool in TOOLS:
        identity, ledgers[tool] = ledger(runs / tool, tool, records)
        require(all(metadata[tool].get(key) == value for key, value in identity.items()),
                f"Reading pilot ledger pin differs for {tool}")
    sources, artifacts, references = {}, {}, {}
    for doc in sorted(matrix):
        source = matrix[doc]["source_sha256"]
        pdf = work / "review-02/candidates/pdfs" / f"{doc}.pdf"
        require(source == original[doc]["source_sha256"]
                and element_review.digest(pdf) == source["pdf"], f"Reading pilot source pin for {doc}")
        sources[doc] = source["pdf"]
        graphs = checked_json(review / "effective" / f"{doc}.json",
                              review_lock["effective_sha256"][doc], "Effective graph")
        overlay = checked_json(layer_path / "final" / f"{doc}.json",
                               layer_pins[doc]["final_sha256"], "Layer overlay")
        references[doc] = (graphs, overlay)
        artifacts[doc] = {}
        require(set(matrix[doc]["tools"]) == set(render_rows[doc]) == set(TOOLS),
                f"Incomplete reading pilot tool cohort for {doc}")
        for tool in TOOLS:
            actual, _ = artifact(runs / tool, doc, ledgers[tool][doc])
            observed = render_rows[doc][tool]
            require(actual == matrix[doc]["tools"][tool]["artifact"] == observed["artifact"],
                    f"Reading pilot artifact pin for {doc}/{tool}")
            status = actual["status"]
            require(status in {"returned", "empty", "refused"}
                    and observed["render_status"] == ("refused" if status == "refused" else "rendered"),
                    f"Unavailable reading pilot render for {doc}/{tool}")
            artifacts[doc][tool] = actual
    return sources, artifacts, references, render_rows, review_lock["effective_sha256"]


def task_inputs(root, sources, artifacts):
    documents, hashes = [], {}
    for name in TASK_FILES:
        path = root / name
        data = path.read_bytes()
        rows = json.loads(data)
        require(isinstance(rows, list) and rows, f"Empty reader review lane {name}")
        documents.extend(rows)
        hashes[name] = sha256(data).hexdigest()
    lock = {
        "version": 1, "element_lock_sha256": LOCK_PIN, "fresh_matrix_sha256": FRESH_MATRIX_PIN,
        "fresh_render_sha256": RENDER_PIN, "task_files_sha256": hashes,
        "source_sha256": sources, "artifacts": artifacts,
    }
    return lock, index_tasks(documents, artifacts)


def break_inputs(root, sources, references, effective_hashes):
    from reflowbench.reading_flow import PROSE

    data = (root / BREAK_FILE).read_bytes()
    records = json.loads(data)
    require(isinstance(records, dict) and records and records.keys() <= sources.keys(),
            "Invalid source break review cohort")
    permitted = {}
    verified_assets = {}
    for doc, row in records.items():
        require(set(row) == {"effective_sha256", "reference_sha256", "pdf_sha256", "breaks", "evidence"}
                and row["effective_sha256"] == effective_hashes[doc]
                and row["reference_sha256"] == references[doc][0]["reference_sha256"]
                and row["pdf_sha256"] == sources[doc], f"Source break review pins differ for {doc}")
        offsets = row["breaks"]
        evidence = row["evidence"]
        nodes = {node["id"]: node["text"] for node in references[doc][0]["nodes"]
                 if node["kind"] in PROSE}
        require(offsets and offsets.keys() == evidence.keys() and offsets.keys() <= nodes.keys(),
                f"Source break review requires evidence on each prose unit for {doc}")
        for node, positions in offsets.items():
            require(isinstance(positions, list) and positions
                    and all(type(offset) is int and 0 < offset < len(nodes[node])
                            for offset in positions)
                    and len(set(positions)) == len(positions),
                    f"Invalid source break positions for {doc}/{node}")
            proof = evidence[node]
            require(set(proof) == {"path", "sha256", "reason"}
                    and isinstance(proof["reason"], str) and proof["reason"].strip(),
                    f"Missing source break justification for {doc}/{node}")
            path = (root / proof["path"]).resolve()
            require(path.is_relative_to((root / "work/read5").resolve())
                    and element_review.digest(path) == proof["sha256"],
                    f"Source break evidence differs for {doc}/{node}")
            verified_assets[proof["path"]] = proof["sha256"]
        permitted[doc] = offsets
    binding = {
        "sha256": sha256(data).hexdigest(),
        "asset_sha256": verified_assets,
        "document_counts": {doc: sum(map(len, offsets.values())) for doc, offsets in permitted.items()},
    }
    return binding, permitted


def report(root, lock, lock_hash, tasks, references, render_rows, permitted_breaks):
    from reflowbench.reading_flow import score_flow
    from reflowbench.reading_text import score_text

    documents = {}
    for doc, artifacts in lock["artifacts"].items():
        graph, overlay = references[doc]
        tools = documents[doc] = {}
        for tool, binding in artifacts.items():
            row = tools[tool] = {"artifact": binding}
            if binding["status"] == "refused":
                continue
            epub = root / "work/rerun5" / tool / f"{doc}.epub"
            row.update(text=counts(score_text(epub, graph, overlay),
                                   "surplus_candidates", "furniture_candidates"),
                       flow=counts(score_flow(epub, graph, permitted_breaks.get(doc)),
                                   "splits", "merges", "inversions"),
                       reader_checks=score_tasks(tasks[doc], tool),
                       screen_fit=screen_fit(render_rows[doc][tool]["observations"]))
            require(element_review.digest(epub) == binding["epub_sha256"],
                    f"Reading pilot EPUB changed during replay for {doc}/{tool}")
    common = [doc for doc, tools in documents.items()
              if all(tools[tool]["artifact"]["status"] == "returned" for tool in TOOLS)]
    pooled = {tool: {column: {key: sum(documents[doc][tool][column][key] for doc in common)
                              for key in COUNTS} for column in COLUMNS} for tool in TOOLS}
    refusals = {tool: [doc for doc, rows in documents.items()
                       if rows[tool]["artifact"]["status"] == "refused"] for tool in TOOLS}
    return {
        "version": 1, "official": False,
        "reader_lock_sha256": lock_hash, "element_lock_sha256": LOCK_PIN,
        "fresh_matrix_sha256": FRESH_MATRIX_PIN, "fresh_render_sha256": RENDER_PIN,
        "flow_break_review": {key: lock["flow_break_review"][key]
                              for key in ("sha256", "document_counts")},
        "documents": documents, "refusals": refusals,
        "common_returned": {"document_ids": common, "tools": pooled},
        "screen_fit_scope": (
            "Four pinned whole-book Chromium spine settings at 360 and 800 CSS pixels, each at 100% and 200% "
            "text scale. A setting passes when rendered content is present, measured text scaling "
            "is applied, and the probe finds no page overflow, clipping or broken images. Local "
            "scrolling is permitted. This checks measured geometry and image loads in one browser, "
            "with no claim about image legibility, image zoom, or reading-system behavior."
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    commands = parser.add_subparsers(dest="command", required=True)
    seal = commands.add_parser("seal")
    seal.add_argument("--lock", type=Path, required=True)
    replay = commands.add_parser("replay")
    replay.add_argument("--lock", type=Path, required=True)
    replay.add_argument("--lock-sha256", required=True)
    replay.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sources, artifacts, references, render_rows, effective_hashes = verify_inputs(args.root)
    lock, tasks = task_inputs(args.root, sources, artifacts)
    lock["version"] = 2
    lock["flow_break_review"], permitted_breaks = break_inputs(
        args.root, sources, references, effective_hashes,
    )
    if args.command == "seal":
        data = element_review.encoded(lock)
        with args.lock.open("xb") as stream:
            stream.write(data)
        print(sha256(data).hexdigest())
    else:
        expected = checked_json(args.lock, args.lock_sha256, "Private reader review lock")
        require(expected == lock, "Private reader observations or pinned inputs differ")
        result = report(args.root, lock, args.lock_sha256, tasks, references, render_rows,
                        permitted_breaks)
        args.output.write_bytes(element_review.encoded(result))


if __name__ == "__main__":
    main()
