"""Run the opt-in pixel and label diagnostic on pinned visual obligations."""

import argparse
from collections import Counter
from pathlib import Path

from reflowbench import doclang_bundle as bundle, visual_challenge
from reflowbench.element_review import encoded
from reflowbench.semantic_reference import digest, require
from scripts.calibration_pilot import BUNDLE_PIN


def run(root, identifier=None, candidate=None):
    ids, archive = bundle.verified_archive(root / "work/doclang5", BUNDLE_PIN)
    reader = bundle.load_json(archive[bundle.READER_LOCK])
    require(set(ids) == reader["artifacts"].keys(), "Visual challenge cohort differs")
    require(identifier is None or identifier in ids, "Unknown document ID")
    documents = {}
    for doc in [identifier] if identifier else ids:
        graph = bundle.load_json(archive[Path("recheck5/effective") / f"{doc}.json"])
        pdf = root / "work/review-02/candidates/pdfs" / f"{doc}.pdf"
        require(digest(pdf) == graph["pdf_sha256"], "Unexpected source PDF bytes")
        source = visual_challenge.references(pdf, graph)
        tools = {"candidate": {}} if candidate else reader["artifacts"][doc]
        documents[doc] = results = {}
        for tool, binding in tools.items():
            if binding.get("status") == "refused":
                results[tool] = {"status": "refused"}
                continue
            epub = candidate or root / "work/rerun5" / tool / f"{doc}.epub"
            artifact = digest(epub)
            require(candidate is not None or artifact == binding["epub_sha256"], "Unexpected EPUB bytes")
            report = visual_challenge.score(epub, graph, source)
            require(digest(epub) == artifact, "EPUB changed during comparison")
            counts = {kind: {"obligations": sum(node["kind"] == kind for node in graph["nodes"]),
                             "reviewed": sum(row["kind"] == kind for row in report["results"]),
                             "pixels": dict(Counter(row["pixels"] for row in report["results"]
                                                    if row["kind"] == kind))}
                      for kind in visual_challenge.KINDS}
            results[tool] = {"status": "compared", "epub_sha256": artifact, "counts": counts, **report}
    return {"version": 1, "official": False, "bundle_sha256": BUNDLE_PIN, "documents": documents}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--id")
    parser.add_argument("--epub", type=Path)
    args = parser.parse_args(argv)
    if (args.id is None) != (args.epub is None):
        parser.error("supply --id and --epub together")
    args.out.write_bytes(encoded(run(args.root, args.id, args.epub)))


if __name__ == "__main__":
    main()
