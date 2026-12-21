import json
from pathlib import Path
import unittest

from reflowbench.reflow_controls import run_controls


class ReflowControlsTest(unittest.TestCase):
    def test_synthetic_positive_and_damage_pairs(self):
        report = run_controls()
        for row in report["checks"]:
            with self.subTest(control=row["name"]):
                self.assertEqual(row["observed"], row["expected"])
        self.assertTrue(report["passed"])

    def test_synthetic_results_match_published_report(self):
        report_path = Path(__file__).resolve().parents[1] / "docs" / "reflow-controls.json"
        published = json.loads(report_path.read_text())
        expected = [row for row in published["checks"] if row["evidence"] == "synthetic"]
        self.assertEqual(run_controls()["checks"], expected)
        self.assertTrue(published["passed"])


if __name__ == "__main__":
    unittest.main()
