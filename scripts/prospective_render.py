"""Render or combine screen-fit observations for the pinned prospective cohort."""

import argparse
from pathlib import Path
import re

from scripts.reading_pilot import COUNTS, SETTINGS, counts, screen_fit
from scripts.render_probe import render
from scripts.reviewed_comparison import digest, nonblank, read_json, require, write_new
from scripts.semantic_pilot import bind_output, checked_json

TOOLS = ("calibre", "pymupdf", "vermicell")


def load_results(path, pin):
    result = checked_json(path, pin, "Prospective results")
    rows = result["documents"]
    ids = [row["id"] for row in rows]
    require(result["official"] is False and len(ids) == len(set(ids)) == 20
            and all(re.fullmatch(r"[a-z0-9][a-z0-9-]*", identifier) for identifier in ids),
            "Invalid prospective document cohort")
    artifacts = {}
    for row in rows:
        require(set(row["tools"]) == set(TOOLS), "Invalid prospective tool cohort")
        artifacts[row["id"]] = {name: row["tools"][name]["artifact"] for name in TOOLS}
    return artifacts


def render_tool(root, artifacts, tool, chrome):
    paths = {}
    for identifier, tools in artifacts.items():
        path, binding = bind_output(root / tool, identifier, tools[tool])
        if path is not None:
            paths[path] = binding["epub_sha256"]
    require(paths, "No EPUBs to render")
    rendered = render(list(paths), chrome)
    rows = {path.stem: {"epub_sha256": pin, "screen_fit": screen_fit(views)}
            for (path, pin), views in zip(paths.items(), rendered["books"], strict=True)}
    for identifier, tools in artifacts.items():
        bind_output(root / tool, identifier, tools[tool])
    return {"browser": rendered["browser"], "rows": rows}


def merge(root, artifacts, results_pin):
    tools, browsers = {}, set()
    common = {identifier for identifier, entries in artifacts.items()
              if all("epub_sha256" in entries[name] for name in TOOLS)}
    for tool in TOOLS:
        data = (root / f"{tool}-fit.json").read_bytes()
        report = read_json(data)
        require(nonblank(report["browser"]), f"Missing browser version for {tool}")
        browsers.add(report["browser"])
        expected = {identifier: entries[tool]["epub_sha256"]
                    for identifier, entries in artifacts.items() if "epub_sha256" in entries[tool]}
        require(expected.keys() == report["rows"].keys(), f"Screen-fit cohort differs for {tool}")
        observed = {}
        for identifier, pin in expected.items():
            row = report["rows"][identifier]
            require(row["epub_sha256"] == pin, f"Screen-fit EPUB pin differs for {tool}/{identifier}")
            score = counts(row["screen_fit"])
            require(score["expected"] == len(SETTINGS) and score["unknown"] == 0,
                    f"Incomplete screen-fit configurations for {tool}/{identifier}")
            observed[identifier] = {"epub_sha256": pin, "screen_fit": score}
        tools[tool] = {
            "fit_sha256": digest(data), "rendered_documents": len(observed),
            "common_rendered_documents": len(common),
            "all_rendered": {key: sum(row["screen_fit"][key] for row in observed.values())
                             for key in COUNTS},
            "common_rendered": {key: sum(observed[identifier]["screen_fit"][key] for identifier in common)
                                for key in COUNTS},
            "unrendered": {identifier: entries[tool] for identifier, entries in artifacts.items()
                           if identifier not in observed},
            "rows": observed,
        }
    require(len(browsers) == 1, "Browser versions differ across screen-fit files")
    return {"version": 1, "official": False, "browser": browsers.pop(),
            "results_sha256": results_pin, "tools": tools}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("work/prospective20-results.json"))
    parser.add_argument("--results-sha256", required=True)
    parser.add_argument("--root", type=Path, default=Path("work/prospective20"))
    modes = parser.add_subparsers(dest="mode", required=True)
    raw = modes.add_parser("render")
    raw.add_argument("--tool", choices=TOOLS, required=True)
    raw.add_argument("--chrome", default="google-chrome")
    raw.add_argument("--out", type=Path)
    combined = modes.add_parser("merge")
    combined.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    artifacts = load_results(args.results, args.results_sha256)
    if args.mode == "render":
        output = args.out or (args.root / f"{args.tool}-fit.json")
        result = render_tool(args.root, artifacts, args.tool, args.chrome)
    else:
        output = args.out
        result = merge(args.root, artifacts, args.results_sha256)
    checked_json(args.results, args.results_sha256, "Prospective results")
    write_new(output, result)


if __name__ == "__main__":
    main()
