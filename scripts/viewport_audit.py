"""Replay prospective screen fit and report failure reasons and optional text overflow attribution."""

import argparse
from collections import Counter
from pathlib import Path

from scripts.prospective_render import TOOLS, load_results
from scripts.reading_pilot import COUNTS, GEOMETRY_ISSUES, SETTINGS, counts, screen_fit
from scripts.render_probe import render
from scripts.reviewed_comparison import nonblank, require, write_new
from scripts.semantic_pilot import bind_output, checked_json

REASONS = (
    *GEOMETRY_ISSUES,
    "missing_chapters",
    "missing_visible_content",
    "text_runs_without_scale_request",
    "text_runs_without_applied_scale",
)
TEXT_OVERFLOW_CATEGORIES = (
    "math", "code", "table", "heading", "url", "link", "caption", "list_item",
    "svg_text", "ordinary_text",
)


def setting_key(width, scale, height):
    return f"{width}x{height}@{scale}x"


def diagnose(observations, *, attribute_text_overflow=False):
    score = screen_fit(observations)
    failures = {}
    text_overflow = {}
    for row in observations:
        scale = row["font_scale"]
        values = row["counts"]
        text = values["rendered_text_runs"]
        requested = values["requested_scale_text_runs"]
        applied = values["applied_scale_text_runs"]
        reasons = {key: values[key] for key in GEOMETRY_ISSUES if values[key]}
        if not values["chapters"]:
            reasons["missing_chapters"] = 1
        if not (text or values["visible_images"]):
            reasons["missing_visible_content"] = 1
        if scale == 2 and requested < text:
            reasons["text_runs_without_scale_request"] = text - requested
        if scale == 2 and applied < requested:
            reasons["text_runs_without_applied_scale"] = requested - applied
        setting = setting_key(row["width_css_px"], scale, row["height_css_px"])
        if reasons:
            failures[setting] = reasons
        if attribute_text_overflow:
            categories = row.get("text_overflow_categories")
            require(isinstance(categories, dict) and categories.keys() == set(TEXT_OVERFLOW_CATEGORIES)
                    and all(type(count) is int and count >= 0 for count in categories.values()),
                    f"Invalid text overflow categories for {setting}")
            require(sum(categories.values()) == values["text_runs_outside_viewport"],
                    f"Text overflow category totals disagree with the probe for {setting}")
            if values["text_runs_outside_viewport"]:
                text_overflow[setting] = {key: count for key, count in categories.items() if count}
    require(score["failed"] == len(failures), "Failure reasons disagree with screen-fit scoring")
    result = {"screen_fit": score, "failed_settings": failures}
    if attribute_text_overflow:
        result["text_overflow_categories"] = text_overflow
    return result


def summarize(rows, *, attribute_text_overflow=False):
    scores = {key: sum(row["screen_fit"][key] for row in rows.values()) for key in COUNTS}
    settings = Counter()
    configurations = Counter()
    sole_reason = Counter()
    documents = Counter()
    multiple_reasons = 0
    for row in rows.values():
        seen = set()
        for setting, reasons in row["failed_settings"].items():
            settings[setting] += 1
            configurations.update(reasons.keys())
            seen.update(reasons)
            multiple_reasons += len(reasons) > 1
            if len(reasons) == 1:
                sole_reason.update(reasons.keys())
        documents.update(seen)
    result = {
        "rendered_documents": len(rows),
        "screen_fit": scores,
        "failed_configurations_by_setting": {
            key: settings[key] for key in (setting_key(*item) for item in sorted(SETTINGS))
        },
        "failed_configurations_with_multiple_reasons": multiple_reasons,
        "reasons": {
            key: {
                "configurations": configurations[key],
                "documents": documents[key],
                "sole_reason_configurations": sole_reason[key],
            }
            for key in REASONS
        },
    }
    if attribute_text_overflow:
        text_runs = Counter()
        by_setting = {setting_key(*setting): Counter() for setting in sorted(SETTINGS)}
        for row in rows.values():
            for setting, categories in row["text_overflow_categories"].items():
                text_runs.update(categories)
                by_setting[setting].update(categories.keys())
        result["text_overflow_categories"] = {
            category: {
                "text_runs": text_runs[category],
                "configurations": sum(counts[category] for counts in by_setting.values()),
                "configurations_by_setting": {
                    setting: counts[category] for setting, counts in by_setting.items()
                },
            }
            for category in TEXT_OVERFLOW_CATEGORIES
        }
    return result


def rendered_ids(artifacts, tool):
    return [identifier for identifier, entries in sorted(artifacts.items())
            if "epub_sha256" in entries[tool]]


def build_report(artifacts, results_pin, baseline, fit_pin, replay, *, attribute_text_overflow=False):
    require(baseline["official"] is False and baseline["results_sha256"] == results_pin
            and set(baseline["tools"]) == set(TOOLS), "Prospective fit does not match results")
    require(nonblank(replay["browser"]), "Missing replay browser version")
    cohorts = {tool: rendered_ids(artifacts, tool) for tool in TOOLS}
    common = set.intersection(*(set(ids) for ids in cohorts.values()))
    books = iter(replay["books"])
    tools = {}
    for tool, identifiers in cohorts.items():
        published = baseline["tools"][tool]
        require(set(identifiers) == published["rows"].keys(),
                f"Published screen-fit cohort differs for {tool}")
        rows = {}
        changed = []
        for identifier in identifiers:
            published_row = published["rows"][identifier]
            pin = artifacts[identifier][tool]["epub_sha256"]
            require(published_row["epub_sha256"] == pin,
                    f"Published screen-fit EPUB pin differs for {tool}/{identifier}")
            observations = next(books, None)
            require(observations is not None, "Replay is missing bound EPUB observations")
            row = rows[identifier] = diagnose(observations, attribute_text_overflow=attribute_text_overflow)
            if row["screen_fit"] != counts(published_row["screen_fit"]):
                changed.append(identifier)
        all_rendered = summarize(rows, attribute_text_overflow=attribute_text_overflow)
        common_rendered = summarize({identifier: rows[identifier] for identifier in sorted(common)},
                                    attribute_text_overflow=attribute_text_overflow)
        tools[tool] = {
            "all_rendered": all_rendered,
            "common_rendered": common_rendered,
            "parity": {
                "changed_document_ids": changed,
                "all_rendered_totals_match": (
                    all_rendered["screen_fit"] == counts(published["all_rendered"])
                    and all_rendered["rendered_documents"] == published["rendered_documents"]
                ),
                "common_rendered_totals_match": (
                    common_rendered["screen_fit"] == counts(published["common_rendered"])
                    and common_rendered["rendered_documents"] == published["common_rendered_documents"]
                ),
            },
            "rows": rows,
        }
    require(next(books, None) is None, "Replay includes unbound EPUB observations")
    report = {
        "version": 1,
        "official": False,
        "browser": replay["browser"],
        "browser_matches_baseline": replay["browser"] == baseline["browser"],
        "results_sha256": results_pin,
        "baseline_fit_sha256": fit_pin,
        "common_document_ids": sorted(common),
        "reason_count_scope": (
            "A setting can have multiple reasons. Configuration counts tally each reason at most "
            "once per setting per document. Document counts tally each reason once per document. "
            "Failed setting details give the probe counter or scale deficit for each reason."
        ),
        "tools": tools,
    }
    if attribute_text_overflow:
        report["text_overflow_category_scope"] = (
            "Each out-of-viewport text run receives one category. In order of precedence, "
            "the probe checks for MathML, code, table or heading ancestry, URL-like rendered text, "
            "then link, figure caption, list item or SVG ancestry. Remaining runs are ordinary text. "
            "A configuration counts once per category present and may include multiple categories. "
            "Per-setting text-run counts omit zero categories."
        )
    return report


def bind_paths(root, artifacts):
    paths = []
    for tool in TOOLS:
        for identifier, entries in sorted(artifacts.items()):
            path, _ = bind_output(root / tool, identifier, entries[tool])
            if path is not None:
                paths.append(path)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("work/prospective20-results.json"))
    parser.add_argument("--results-sha256", required=True)
    parser.add_argument("--fit", type=Path, default=Path("docs/prospective20-fit.json"))
    parser.add_argument("--fit-sha256", required=True)
    parser.add_argument("--root", type=Path, default=Path("work/prospective20"))
    parser.add_argument("--chrome", default="google-chrome")
    parser.add_argument("--attribute-text-overflow", action="store_true",
                        help="Count out-of-viewport text runs and configurations by element category")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    artifacts = load_results(args.results, args.results_sha256)
    baseline = checked_json(args.fit, args.fit_sha256, "Prospective fit")
    paths = bind_paths(args.root, artifacts)
    require(paths, "No bound EPUBs to render")
    replay = render(paths, args.chrome, attribute_text_overflow=args.attribute_text_overflow)
    bind_paths(args.root, artifacts)
    checked_json(args.results, args.results_sha256, "Prospective results")
    checked_json(args.fit, args.fit_sha256, "Prospective fit")
    write_new(args.out, build_report(
        artifacts, args.results_sha256, baseline, args.fit_sha256, replay,
        attribute_text_overflow=args.attribute_text_overflow,
    ))


if __name__ == "__main__":
    main()
