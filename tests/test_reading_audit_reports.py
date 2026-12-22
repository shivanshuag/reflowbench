"""Check published reading audits using only the reports and their frozen inputs."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import unittest


DOCS = Path(__file__).resolve().parents[1] / "docs"
STATES = ("passed", "failed", "unknown")
MATH_AXES = ("placement", "coverage", "structure", "joint")


def load(name):
    return json.loads((DOCS / name).read_bytes())


def pin(name):
    return sha256((DOCS / name).read_bytes()).hexdigest()


class ReadingAuditReportsTest(unittest.TestCase):
    def test_passage_pins_and_totals(self):
        report = load("passage-audit20.json")
        frozen = load("prospective20.json")
        references = load("prospective20-lock.json")["documents"]
        self.assertIs(report["official"], False)
        self.assertEqual(report["frozen_scores_sha256"], pin("prospective20.json"))
        self.assertEqual(report["selection_sha256"], pin("prospective20-selection.json"))
        self.assertEqual(report["reference_lock_sha256"], pin("prospective20-lock.json"))
        audit_source = DOCS.parent / "reflowbench" / "passage_audit.py"
        self.assertEqual(report["audit_code_sha256"], sha256(audit_source.read_bytes()).hexdigest())
        self.assertEqual(report["common_scored"]["ids"], frozen["common_scored"]["ids"])
        documents = {row["id"]: row for row in report["documents"]}
        self.assertEqual(list(documents), [row["id"] for row in frozen["documents"]])
        self.assertEqual(len(documents), len(report["documents"]))
        for row in frozen["documents"]:
            identifier = row["id"]
            audited = documents[identifier]
            for key in ("reference_sha256", "pdf_sha256"):
                self.assertEqual(audited[key], references[identifier][key])
            for tool, original in row["tools"].items():
                entry = audited["tools"][tool]
                self.assertEqual(entry["status"], original["artifact"]["status"])
                if "scores" not in original:
                    self.assertNotIn("passages", entry)
                    self.assertEqual(entry["unavailable_passages"], references[identifier]["prose"])
                    continue
                self.assertEqual(entry["epub_sha256"], original["artifact"]["epub_sha256"])
                literal = Counter(passage["literal"] for passage in entry["passages"].values())
                expected = original["scores"]["text"]
                self.assertEqual(len(entry["passages"]), expected["expected"])
                self.assertEqual({state: literal[state] for state in STATES},
                                 {state: expected[state] for state in STATES})
                preserved = sum(passage["audit"] == "passed" for passage in entry["passages"].values())
                self.assertLessEqual(sum(entry["content_flow"].values()), preserved)

        for summary, ids in ((report["all_scored"], documents),
                             (report["common_scored"]["tools"], report["common_scored"]["ids"])):
            for tool, counts in summary.items():
                entries = [documents[identifier]["tools"][tool] for identifier in ids]
                passages = [p for entry in entries for p in entry.get("passages", {}).values()]
                self.assertEqual(counts["expected"], len(passages))
                self.assertEqual(counts["epubs"], sum("passages" in entry for entry in entries))
                for axis in ("literal", "audit"):
                    states = Counter(p[axis] for p in passages)
                    self.assertEqual(counts[axis], {state: states[state] for state in STATES})
                self.assertEqual(counts["transitions"], Counter(f'{p["literal"]}_to_{p["audit"]}' for p in passages))
                self.assertEqual(counts["evidence"], Counter(p["evidence"] for p in passages if "evidence" in p))
                paired = Counter()
                for entry in entries:
                    paired.update(entry.get("content_flow", {}))
                self.assertEqual(counts["content_flow"], paired)
                self.assertEqual(counts["skipped_passages"], sum(e.get("unavailable_passages", 0) for e in entries))

    def test_viewport_pins_and_attribution(self):
        report = load("viewport-audit20.json")
        fit = load("prospective20-fit.json")
        self.assertIs(report["official"], False)
        self.assertEqual(report["results_sha256"], pin("prospective20.json"))
        self.assertEqual(report["baseline_fit_sha256"], pin("prospective20-fit.json"))
        self.assertEqual(report["browser"], fit["browser"])
        common = report["common_document_ids"]
        self.assertEqual(set(common), set.intersection(*(set(tool["rows"]) for tool in fit["tools"].values())))
        for tool, result in report["tools"].items():
            baseline = fit["tools"][tool]
            rows = result["rows"]
            self.assertEqual(rows.keys(), baseline["rows"].keys())
            for identifier, row in rows.items():
                self.assertEqual(row["screen_fit"], baseline["rows"][identifier]["screen_fit"])
                self.assertEqual(len(row["failed_settings"]), row["screen_fit"]["failed"])
                self.assertEqual(
                    {setting: sum(values.values()) for setting, values in row["text_overflow_categories"].items()},
                    {setting: reasons["text_runs_outside_viewport"] for setting, reasons in row["failed_settings"].items()
                     if "text_runs_outside_viewport" in reasons},
                )
            for scope, ids in (("all_rendered", rows), ("common_rendered", common)):
                summary = result[scope]
                self.assertEqual(summary["screen_fit"], baseline[scope])
                self.assertEqual(summary["rendered_documents"], len(ids))
                failures = Counter(setting for identifier in ids for setting in rows[identifier]["failed_settings"])
                by_setting = summary["failed_configurations_by_setting"]
                self.assertEqual(by_setting, {setting: failures[setting] for setting in by_setting})
                attributed = [(setting, counts) for identifier in ids
                              for setting, counts in rows[identifier]["text_overflow_categories"].items()]
                categories = summary["text_overflow_categories"]
                self.assertTrue(all(counts.keys() <= categories.keys() for _, counts in attributed))
                for category, counts in categories.items():
                    configs = Counter(setting for setting, values in attributed if category in values)
                    self.assertEqual(counts["text_runs"], sum(values.get(category, 0) for _, values in attributed))
                    self.assertEqual(counts["configurations"], sum(configs.values()))
                    self.assertEqual(counts["configurations_by_setting"],
                                     {setting: configs[setting] for setting in by_setting})

    def test_math_controls_and_frozen_verdicts(self):
        report = load("math-windows20.json")
        frozen = load("prospective20.json")
        self.assertIs(report["official"], False)
        self.assertIs(report["text_prose_windows"], True)
        self.assertEqual(report["results_sha256"], pin("prospective20.json"))
        self.assertEqual(set(report["controls"]), {"original_intact", "original_substituted",
                                                    "split_intact", "split_substituted"})
        for name, control in report["controls"].items():
            self.assertEqual(set(control), set(MATH_AXES))
            before_known = 47 if name.startswith("split") else 78
            for axis, transitions in control.items():
                state = "failed" if name.endswith("substituted") and axis != "placement" else "passed"
                expected = {f"{state}_to_{state}": before_known}
                if before_known == 47:
                    expected[f"unknown_to_{state}"] = 31
                self.assertEqual(transitions, expected)

        for tool, result in report["tools"].items():
            frozen_scores = {row["id"]: row["tools"][tool].get("scores", {}) for row in frozen["documents"]}
            self.assertEqual(result["documents"].keys(), {
                identifier for identifier, scores in frozen_scores.items()
                if scores.get("inline_math_joint", {}).get("expected", 0)
            })
            for axis in MATH_AXES:
                total = Counter()
                for identifier, document in result["documents"].items():
                    transitions = document[axis]
                    expected = frozen_scores[identifier][f"inline_math_{axis}"]
                    self.assertEqual(sum(transitions.values()), expected["expected"])
                    for state in STATES[:2]:
                        self.assertEqual(transitions.get(f"{state}_to_{state}", 0), expected[state])
                    self.assertEqual(sum(count for name, count in transitions.items() if name.startswith("unknown_to_")),
                                     expected["unknown"])
                    slots = result["changed_slots"].get(identifier, {})
                    revised = [slot for slot in slots.values() if slot["before"][axis] != slot["after"][axis]]
                    self.assertTrue(all(slot["before"][axis] is None and type(slot["after"][axis]) is bool
                                        for slot in revised))
                    self.assertEqual(transitions.get("unknown_to_passed", 0),
                                     sum(slot["after"][axis] is True for slot in revised))
                    self.assertEqual(transitions.get("unknown_to_failed", 0),
                                     sum(slot["after"][axis] is False for slot in revised))
                    total.update(transitions)
                self.assertEqual(result["transitions"][axis], total)

    def test_display_crop_pin_and_flags(self):
        report = load("display-crop5.json")
        calibration = load("calibration5.json")
        self.assertIs(report["official"], False)
        self.assertEqual(report["bundle_sha256"], calibration["bundle_sha256"])
        self.assertEqual(report["documents"].keys(), calibration["documents"].keys())
        flags = []
        for identifier, tools in report["documents"].items():
            self.assertEqual(tools.keys(), calibration["documents"][identifier].keys())
            for tool, row in tools.items():
                frozen = calibration["documents"][identifier][tool]
                self.assertEqual(row["status"], "compared" if frozen["status"] == "returned" else "refused")
                if row["status"] == "refused":
                    continue
                self.assertEqual(row["possible_severe_crop"], len(row["flagged_equations"]))
                self.assertLessEqual(row["possible_severe_crop"], row["reviewed_crops"])
                self.assertLessEqual(row["reviewed_crops"], row["obligations"])
                flags.extend((identifier, tool, equation) for equation in row["flagged_equations"])
        self.assertEqual(flags, [("plos-one-0337884", "vermicell", "pone.0337884.e147")])
