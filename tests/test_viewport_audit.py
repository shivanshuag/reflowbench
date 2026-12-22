import unittest

from scripts.prospective_render import TOOLS
from scripts.reading_pilot import GEOMETRY_COUNTS, SETTINGS, screen_fit
from scripts.viewport_audit import TEXT_OVERFLOW_CATEGORIES, build_report, diagnose, summarize


def observations(**overrides):
    return [
        {
            "width_css_px": width,
            "font_scale": scale,
            "height_css_px": height,
            "counts": {
                **dict.fromkeys(GEOMETRY_COUNTS, 0),
                "chapters": 1,
                "rendered_text_runs": 3,
                "requested_scale_text_runs": 3 if scale == 2 else 0,
                "applied_scale_text_runs": 3 if scale == 2 else 0,
                **(overrides if (width, scale) == (360, 2) else {}),
            },
        }
        for width, scale, height in sorted(SETTINGS)
    ]


class ViewportAuditTest(unittest.TestCase):
    def test_attributes_outside_text_and_counts_configurations_once_per_category(self):
        views = observations(text_runs_outside_viewport=3)
        for view in views:
            view["text_overflow_categories"] = dict.fromkeys(TEXT_OVERFLOW_CATEGORIES, 0)
        views[1]["text_overflow_categories"].update({"table": 2, "ordinary_text": 1})
        row = diagnose(views, attribute_text_overflow=True)
        self.assertEqual(row["text_overflow_categories"], {"360x900@2x": {"table": 2, "ordinary_text": 1}})
        self.assertNotIn("text_overflow_categories", diagnose(views))
        totals = summarize({"one": row, "two": row}, attribute_text_overflow=True)
        categories = totals["text_overflow_categories"]
        self.assertEqual(categories["table"], {
            "text_runs": 4,
            "configurations": 2,
            "configurations_by_setting": {
                "360x900@1x": 0, "360x900@2x": 2, "800x900@1x": 0, "800x900@2x": 0,
            },
        })
        self.assertEqual(sum(category["text_runs"] for category in categories.values()), 6)
        self.assertEqual(categories["ordinary_text"]["configurations"], 2)
        self.assertEqual(categories["url"]["configurations"], 0)

        views[1]["text_overflow_categories"]["table"] = 3
        with self.assertRaisesRegex(ValueError, "category totals disagree"):
            diagnose(views, attribute_text_overflow=True)
        views[1]["text_overflow_categories"]["custom-tag"] = 1
        with self.assertRaisesRegex(ValueError, "Invalid text overflow categories"):
            diagnose(views, attribute_text_overflow=True)

    def test_reports_overlaps_and_matches_the_existing_score(self):
        views = observations(
            requested_scale_text_runs=2,
            applied_scale_text_runs=1,
            viewport_overflow_chapters=1,
            text_runs_clipped=2,
            broken_images=3,
            text_runs_local_scroll=5,
            text_runs_under_12_css_px=6,
            private_evidence="omitted",
        )
        row = diagnose(views)
        self.assertEqual(row["screen_fit"], screen_fit(views))
        self.assertEqual(row["failed_settings"], {"360x900@2x": {
            "viewport_overflow_chapters": 1,
            "text_runs_clipped": 2,
            "broken_images": 3,
            "text_runs_without_scale_request": 1,
            "text_runs_without_applied_scale": 1,
        }})
        totals = summarize({"a": row, "b": diagnose(observations(broken_images=1))})
        self.assertEqual(totals["failed_configurations_by_setting"]["360x900@2x"], 2)
        self.assertEqual(totals["failed_configurations_with_multiple_reasons"], 1)
        self.assertEqual(totals["reasons"]["broken_images"], {
            "configurations": 2,
            "documents": 2,
            "sole_reason_configurations": 1,
        })

    def test_counts_each_affected_document_once_per_reason(self):
        views = observations(broken_images=1)
        views[0]["counts"]["broken_images"] = 2
        totals = summarize({"a": diagnose(views)})
        self.assertEqual(totals["reasons"]["broken_images"], {
            "configurations": 2,
            "documents": 1,
            "sole_reason_configurations": 2,
        })

    def test_absent_content_and_empty_chapter_counts_can_overlap(self):
        row = diagnose(observations(chapters=0, rendered_text_runs=0,
                                    requested_scale_text_runs=0, applied_scale_text_runs=0))
        self.assertEqual(row["failed_settings"], {"360x900@2x": {
            "missing_chapters": 1,
            "missing_visible_content": 1,
        }})
        with self.assertRaisesRegex(ValueError, "Incomplete screen-fit evidence"):
            diagnose(observations()[:-1])

    def test_compares_document_and_cohort_parity(self):
        shared = {"epub_sha256": "shared"}
        partial = {"epub_sha256": "partial"}
        artifacts = {
            "shared": dict.fromkeys(TOOLS, shared),
            "partial": {**dict.fromkeys(TOOLS, {}), "calibre": partial},
        }
        good = screen_fit(observations())
        baseline = {
            "official": False,
            "results_sha256": "results",
            "browser": "Chrome/published",
            "tools": {},
        }
        for tool in TOOLS:
            rows = {"shared": {**shared, "screen_fit": good}}
            if tool == "calibre":
                rows["partial"] = {**partial, "screen_fit": good}
            baseline["tools"][tool] = {
                "rows": rows,
                "all_rendered": {key: count * len(rows) for key, count in good.items()},
                "rendered_documents": len(rows),
                "common_rendered": good,
                "common_rendered_documents": 1,
            }
        replay = {
            "browser": "Chrome/replay",
            "books": [observations(broken_images=1), *(observations() for _ in TOOLS)],
        }
        report = build_report(artifacts, "results", baseline, "fit", replay)
        self.assertFalse(report["browser_matches_baseline"])
        self.assertEqual(report["common_document_ids"], ["shared"])
        self.assertEqual(report["tools"]["calibre"]["parity"], {
            "changed_document_ids": ["partial"],
            "all_rendered_totals_match": False,
            "common_rendered_totals_match": True,
        })
        baseline["tools"]["calibre"]["rows"]["partial"]["epub_sha256"] = "stale"
        with self.assertRaisesRegex(ValueError, "Published screen-fit EPUB pin differs"):
            build_report(artifacts, "results", baseline, "fit", replay)
