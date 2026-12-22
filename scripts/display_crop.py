"""Run the opt-in display-raster truncation diagnostic on the pinned cohort."""

import argparse
from pathlib import Path

from reflowbench import display_crop, doclang_bundle as bundle
from reflowbench.element_review import encoded
from reflowbench.semantic_reference import digest, require
from scripts.calibration_pilot import BUNDLE_PIN


def run(root, identifier=None, candidate=None, *, include_padded=False):
    ids, archive = bundle.verified_archive(root / "work/doclang5", BUNDLE_PIN)
    reader = bundle.load_json(archive[bundle.READER_LOCK])
    require(set(ids) == reader["artifacts"].keys(), "Display crop cohort differs")
    require(identifier is None or identifier in ids, "Unknown document ID")
    documents = {}
    for doc in [identifier] if identifier else ids:
        graph = bundle.load_json(archive[Path("recheck5/effective") / f"{doc}.json"])
        pdf = root / "work/review-02/candidates/pdfs" / f"{doc}.pdf"
        require(digest(pdf) == graph["pdf_sha256"], "Unexpected source PDF bytes")
        source = display_crop.references(pdf, graph)
        obligations = sum(node["kind"] == "display-math" for node in graph["nodes"])
        tools = {"candidate": {}} if candidate else reader["artifacts"][doc]
        documents[doc] = results = {}
        for tool, binding in tools.items():
            if binding.get("status") == "refused":
                results[tool] = {"status": "refused"}
                continue
            epub = candidate or root / "work/rerun5" / tool / f"{doc}.epub"
            artifact = digest(epub)
            require(candidate is not None or artifact == binding["epub_sha256"], "Unexpected EPUB bytes")
            result = display_crop.score(epub, source, obligations, include_padded=include_padded)
            require(digest(epub) == artifact, "EPUB changed during comparison")
            results[tool] = {"status": "compared", **result}
    report = {"version": 1, "official": False, "bundle_sha256": BUNDLE_PIN, "documents": documents}
    if include_padded:
        report["include_padded"] = True
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--id")
    parser.add_argument("--epub", type=Path)
    parser.add_argument("--include-padded", action="store_true",
                        help="Also look for severe crops surrounded by a white border")
    args = parser.parse_args(argv)
    if (args.id is None) != (args.epub is None):
        parser.error("supply --id and --epub together")
    args.out.write_bytes(encoded(run(args.root, args.id, args.epub, include_padded=args.include_padded)))


if __name__ == "__main__":
    main()
