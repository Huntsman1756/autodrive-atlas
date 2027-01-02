"""Guard for the lesson learnt in #48.

Fixtures that simulate structured data must copy field and column names from the
real sources in the repo (catalog, NHTSA SGO CSV, pipeline output) instead of
inventing keys such as `type`.
"""

from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime
from pathlib import Path

from app import share
from app.catalog import load_catalog

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"

# Column names of the official NHTSA SGO incident reports CSV used by the
# collector and the `/compartir/` figure.
REPORT_COLUMNS = frozenset(
    {
        "Report ID",
        "Report Version",
        "Same Incident ID",
        "Incident Date",
        "Report Month",
        "Report Submission Date",
        "Automation System Engaged?",
        "Make",
        "Model",
        "Final Report",
    }
)


def load_fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def unknown_report_columns(reports) -> list[str]:
    """Report keys that do not exist in the real NHTSA SGO schema."""
    return sorted({key for report in reports for key in report} - REPORT_COLUMNS)


def unknown_catalog_urls(links: dict) -> list[str]:
    """Fixture URLs that are not real sources in data/catalog.json."""
    real = {entry.provenance.source_url for entry in load_catalog().entries}
    return sorted(set(links) - real)


class FixtureSchemaRuleTest(unittest.TestCase):
    def test_flags_invented_column_like_the_one_in_the_lesson(self):
        bad = [{"Report ID": "1", "Report Version": "1", "type": "collision"}]
        self.assertEqual(unknown_report_columns(bad), ["type"])

    def test_accepts_real_report_columns(self):
        good = [{"Report ID": "1", "Report Version": "1", "Incident Date": "2026-01-10"}]
        self.assertEqual(unknown_report_columns(good), [])

    def test_flags_invented_catalog_url(self):
        self.assertEqual(
            unknown_catalog_urls({"https://example.gov/invented": 200}),
            ["https://example.gov/invented"],
        )


class RepoFixturesConformanceTest(unittest.TestCase):
    def test_report_fixtures_only_use_real_columns(self):
        self.assertEqual(unknown_report_columns(load_fixture("nhtsa_sgo_reports.json")), [])
        self.assertEqual(unknown_report_columns(load_fixture("share_month.json")["reports"]), [])

    def test_catalog_links_fixture_only_uses_real_catalog_urls(self):
        links = load_fixture("catalog_links.json")
        self.assertEqual(unknown_catalog_urls(links), [])
        for url, status in links.items():
            self.assertIsInstance(status, int, f"{url} must record an HTTP status")
            self.assertFalse(isinstance(status, bool))

    def test_share_month_fixture_keys_match_pipeline_output(self):
        fixture = load_fixture("share_month.json")
        records = [{"payload": report} for report in fixture["reports"]]
        real = share.monthly_figure(records, today=datetime(2027, 1, 1, tzinfo=UTC).date())
        self.assertIsNotNone(real)
        self.assertEqual(set(fixture["esperado"]), set(real))
        self.assertEqual(set(fixture["esperado"]["cifras"]), set(real["cifras"]))


if __name__ == "__main__":
    unittest.main()
