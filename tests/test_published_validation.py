"""Check published validation provenance and denominators without local runs."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import unittest

from scripts.matrix_run import summarize_track
from scripts.validation20 import SELECTION_PIN, TRACKS, diagnostic_totals

DOCS = Path(__file__).resolve().parents[1] / "docs"
COUNTS = ("expected", "passed", "failed", "unknown")


def published(filename):
    return json.loads((DOCS / filename).read_bytes())


def pin(filename):
    return sha256((DOCS / filename).read_bytes()).hexdigest()


class PublishedValidationTest(unittest.TestCase):
    def assert_partition(self, score):
        self.assertTrue(all(type(score[key]) is int and score[key] >= 0 for key in COUNTS))
        self.assertEqual(score["expected"], sum(score[key] for key in COUNTS[1:]))

    def test_cohorts_are_disjoint(self):
        prospective = [row["id"] for row in published("prospective20-selection.json")["documents"]]
        validation = published("validation20-selection.json")
        historical = [row["id"] for row in validation["documents"]]
        calibration = set(published("calibration5.json")["documents"])
        self.assertEqual(len(prospective), 20)
        self.assertEqual(len(historical), 20)
        self.assertEqual(len(calibration), 5)
        self.assertEqual(len(set(prospective + historical) | calibration), 45)
        self.assertEqual(set(validation["calibration_ids"]), calibration)

    def test_historical_pins_and_denominators(self):
        selection = published("validation20-selection.json")
        source = published("matrix50.json")
        report = published("validation20.json")
        historical = {row["id"]: row for row in source["documents"]}
        self.assertEqual(report["selection_sha256"], pin("validation20-selection.json"))
        self.assertEqual(report["selection_sha256"], SELECTION_PIN)
        self.assertEqual(report["freeze_sha256"], selection["freeze_sha256"])
        self.assertEqual(report["freeze_sha256"], source["freeze_sha256"])
        rows = report["documents"]
        self.assertEqual([row["id"] for row in rows], [row["id"] for row in selection["documents"]])
        self.assertEqual(report["document_count"], len(rows))
        for tool, metadata in report["tools"].items():
            self.assertEqual(metadata, selection["tools"][tool])
            self.assertEqual(metadata, source["tools"][tool])
        for row in rows:
            original = historical[row["id"]]
            self.assertEqual(row["source_sha256"], original["source_sha256"])
            for tool, result in row["tools"].items():
                old = original["tools"][tool]
                self.assertEqual({key: result[key] for key in old}, old)
                if result["artifact"]["status"] == "refused":
                    ordered = result["editorial_ordered"]
                    self.assertEqual(ordered["edits"], ordered["ref_chars"])
                for field, denominator in row["diagnostic_reference"].items():
                    if "epub_sha256" not in result["artifact"] or denominator is None:
                        self.assertNotIn(field, result)
                    else:
                        self.assert_partition(result[field])
                        self.assertEqual(result[field]["expected"], denominator)
        for track, tools in TRACKS.items():
            self.assertEqual(report["tracks"][track], summarize_track(track, tools, rows))
        for field, totals in report["diagnostics"].items():
            for tool, values in totals.items():
                self.assertEqual(values, diagnostic_totals(rows, tool, field))
                denominator = sum(row["diagnostic_reference"][field] or 0 for row in rows)
                self.assertEqual(values["scored_units"]["expected"] + values["units_with_no_epub"],
                                 denominator)

    def test_prospective_pins_and_denominators(self):
        selection = published("prospective20-selection.json")
        lock = published("prospective20-lock.json")
        report = published("prospective20.json")
        fit = published("prospective20-fit.json")
        self.assertEqual(lock["selection_sha256"], pin("prospective20-selection.json"))
        self.assertEqual(report["selection_sha256"], lock["selection_sha256"])
        self.assertEqual(report["reference_lock_sha256"], pin("prospective20-lock.json"))
        self.assertEqual(fit["results_sha256"], pin("prospective20.json"))
        chosen = {row["id"]: row for row in selection["documents"]}
        rows = {row["id"]: row for row in report["documents"]}
        self.assertEqual(len(report["documents"]), len(rows))
        self.assertEqual(rows.keys(), chosen.keys())
        self.assertEqual(rows.keys(), lock["documents"].keys())
        tools = report["tools"]
        self.assertEqual(tools.keys(), fit["tools"].keys())
        for identifier, row in rows.items():
            self.assertEqual(row["reference"], lock["documents"][identifier])
            for key in ("source_sha256", "pdf_sha256"):
                self.assertEqual(row["reference"][key], chosen[identifier][key])
            self.assertEqual(row["tools"].keys(), tools.keys())

        common = [identifier for identifier, row in rows.items()
                  if all("scores" in entry for entry in row["tools"].values())]
        self.assertEqual(report["common_scored"]["ids"], common)
        for tool in tools:
            entries = {identifier: row["tools"][tool] for identifier, row in rows.items()}
            observed = {identifier: entry["scores"] for identifier, entry in entries.items()
                        if "scores" in entry}
            refused = {identifier: entry["artifact"] for identifier, entry in entries.items()
                       if entry["artifact"]["status"] == "refused"}
            self.assertEqual(report["refusals"][tool], list(refused))
            self.assertEqual(entries.keys() - observed.keys(), refused.keys())
            all_counts, common_counts = {}, {}
            for identifier, scores in observed.items():
                for axis, score in scores.items():
                    self.assert_partition(score)
                    ref = "inline_math" if axis.startswith("inline_math") else "prose"
                    self.assertEqual(score["expected"], rows[identifier]["reference"][ref])
                    all_counts.setdefault(axis, Counter()).update(score)
                    common_counts.setdefault(axis, Counter())
                    if identifier in common:
                        common_counts[axis].update(score)
            self.assertEqual(report["all_scored"][tool], all_counts)
            self.assertEqual(report["common_scored"]["tools"][tool], common_counts)
            for axis, totals in all_counts.items():
                reference = "inline_math" if axis.startswith("inline_math") else "prose"
                corpus_total = sum(row["reference"][reference] for row in rows.values())
                refused_total = sum(rows[identifier]["reference"][reference] for identifier in refused)
                self.assertEqual(totals["expected"] + refused_total, corpus_total)

            tool_fit = fit["tools"][tool]
            self.assertEqual(tool_fit["rows"].keys(), observed.keys())
            self.assertEqual(tool_fit["unrendered"], refused)
            self.assertEqual(tool_fit["rendered_documents"], len(observed))
            self.assertEqual(tool_fit["common_rendered_documents"], len(common))
            sum_fit, sum_common = Counter(), Counter()
            for identifier, row in tool_fit["rows"].items():
                self.assertEqual(row["epub_sha256"], entries[identifier]["artifact"]["epub_sha256"])
                score = row["screen_fit"]
                self.assert_partition(score)
                self.assertEqual(score["expected"], 4)
                sum_fit.update(score)
                if identifier in common:
                    sum_common.update(score)
            self.assertEqual(tool_fit["all_rendered"], sum_fit)
            self.assertEqual(tool_fit["common_rendered"], sum_common)
