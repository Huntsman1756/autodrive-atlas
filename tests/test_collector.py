import copy
import json
import unittest
from pathlib import Path

from app.collector import deduplicate_reports

FIXTURE = Path(__file__).parent / "fixtures" / "nhtsa_sgo_reports.json"


def load_reports():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class CollectorTest(unittest.TestCase):
    def test_exact_duplicate_appears_once(self):
        reports = [
            {"Report ID": "1", "Report Version": "1", "Same Incident ID": "A", "Make": "X"},
            {"Report ID": "1", "Report Version": "1", "Same Incident ID": "A", "Make": "X"},
        ]
        result = deduplicate_reports(reports)
        self.assertEqual(len(result), 1)
        self.assertEqual(len(result[0]["reports"]), 1)

    def test_higher_version_replaces_lower_version(self):
        reports = load_reports()
        result = deduplicate_reports(reports)
        incident = next(g for g in result if g["same_incident_id"] == "INC-900")
        versions = {r["Report ID"]: r["Report Version"] for r in incident["reports"]}
        self.assertEqual(versions["10001"], "2")
        self.assertIn("Final Report", next(r for r in incident["reports"] if r["Report ID"] == "10001"))

    def test_order_does_not_matter_for_version_selection(self):
        reports = load_reports()
        reversed_result = deduplicate_reports(list(reversed(reports)))
        self.assertEqual(deduplicate_reports(reports), reversed_result)

    def test_same_incident_groups_distinct_report_ids_without_merging_fields(self):
        reports = load_reports()
        incident = next(g for g in deduplicate_reports(reports) if g["same_incident_id"] == "INC-900")
        self.assertEqual([r["Report ID"] for r in incident["reports"]], ["10001", "10002"])
        self.assertEqual(
            [r["Automation System Engaged?"] for r in incident["reports"]], ["ADS", "ADAS"]
        )
        self.assertNotIn("Final Report", incident["reports"][1])

    def test_ads_and_adas_same_logic_no_cross_duplicates(self):
        reports = [
            {"Report ID": "1", "Report Version": "1", "Same Incident ID": "A", "Automation System Engaged?": "ADS"},
            {"Report ID": "1", "Report Version": "1", "Same Incident ID": "A", "Automation System Engaged?": "ADAS"},
        ]
        result = deduplicate_reports(reports)
        self.assertEqual(sum(len(g["reports"]) for g in result), 1)

    def test_idempotent(self):
        reports = load_reports()
        once = deduplicate_reports(reports)
        original = copy.deepcopy(once)
        twice = deduplicate_reports(once)
        self.assertEqual(once, twice)
        self.assertEqual(once, original)

    def test_deterministic_same_input_same_output(self):
        reports = load_reports()
        self.assertEqual(deduplicate_reports(reports), deduplicate_reports(load_reports()))

    def test_report_without_same_incident_id_is_its_own_group(self):
        reports = [
            {"Report ID": "1", "Report Version": "1", "Same Incident ID": "", "Make": "X"},
            {"Report ID": "2", "Report Version": "1", "Make": "X"},
            {"Report ID": "3", "Report Version": "1", "Same Incident ID": "A", "Make": "X"},
        ]
        result = deduplicate_reports(reports)
        self.assertEqual(len(result), 3)
        groups = {tuple(r["Report ID"] for r in g["reports"]): g for g in result}
        self.assertEqual(groups[("1",)]["same_incident_id"], "")
        self.assertEqual(groups[("2",)]["same_incident_id"], "")
        self.assertEqual(groups[("3",)]["same_incident_id"], "A")
        self.assertEqual(groups[("1",)]["reports"][0]["Same Incident ID"], "")
        self.assertNotIn("Same Incident ID", groups[("2",)]["reports"][0])

    def test_missing_report_id_or_version_raises(self):
        for report in (
            {"Report Version": "1", "Same Incident ID": "A"},
            {"Report ID": "1", "Same Incident ID": "A"},
            {"Report ID": "1", "Report Version": "", "Same Incident ID": "A"},
        ):
            with self.assertRaises(ValueError):
                deduplicate_reports([report])


if __name__ == "__main__":
    unittest.main()
