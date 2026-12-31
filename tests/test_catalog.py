import copy
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pydantic import ValidationError  # noqa: E402

from app.catalog import (  # noqa: E402
    DEFAULT_CATALOG_PATH,
    Catalog,
    load_catalog,
)
from scripts import check_links  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "catalog_links.json"


def raw_catalog():
    return json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))


class CatalogSchemaTest(unittest.TestCase):
    def test_catalog_is_valid_and_covers_every_required_jurisdiction(self):
        catalog = load_catalog()
        jurisdictions = {entry.payload.jurisdiction for entry in catalog.entries}
        self.assertTrue(
            {"UNECE", "EU", "DE", "UK", "ES", "FR", "JP", "CN", "KR", "SG", "US-FED", "US-CA"} <= jurisdictions
        )
        ids = [entry.payload.id for entry in catalog.entries]
        self.assertEqual(len(ids), len(set(ids)))
        for entry in catalog.entries:
            self.assertEqual(entry.kind, "regulation")
            self.assertTrue(entry.provenance.source_url.startswith("https://"))
            self.assertRegex(entry.provenance.evidence_hash, r"^[0-9a-f]{64}$")

    def test_invalid_entry_payload_rejected(self):
        mutations = [
            ("jurisdiction", "XX"),
            ("region", "asia"),
            ("sae_levels", []),
            ("sae_levels", ["L3", "L3"]),
            ("sae_levels", ["L9"]),
            ("status", "draft"),
            ("id", "Bad ID"),
            ("summary", "   "),
            ("instrument", ""),
            ("unexpected", "field"),
        ]
        for field, value in mutations:
            with self.subTest(field=field, value=value):
                data = raw_catalog()
                data["entries"][0]["payload"][field] = value
                with self.assertRaises(ValidationError):
                    Catalog.model_validate(data)

    def test_invalid_provenance_and_kind_rejected(self):
        for path, value in [
            (("provenance", "source_url"), "http://unece.org/x"),
            (("provenance", "verified_at"), "2099-01-01"),
            (("provenance", "evidence_hash"), "abc"),
            (("provenance", "authority"), ""),
        ]:
            with self.subTest(path=path):
                data = raw_catalog()
                data["entries"][0][path[0]][path[1]] = value
                with self.assertRaises(ValidationError):
                    Catalog.model_validate(data)
        data = raw_catalog()
        del data["entries"][0]["provenance"]["license"]
        with self.assertRaises(ValidationError):
            Catalog.model_validate(data)
        data = raw_catalog()
        data["entries"][0]["kind"] = "permit"
        with self.assertRaises(ValidationError):
            Catalog.model_validate(data)

    def test_catalog_rejects_missing_jurisdiction_and_duplicate_ids(self):
        data = raw_catalog()
        data["entries"] = [e for e in data["entries"] if e["payload"]["jurisdiction"] != "SG"]
        with self.assertRaises(ValidationError):
            Catalog.model_validate(data)

        data = raw_catalog()
        duplicate = copy.deepcopy(data["entries"][0])
        data["entries"].append(duplicate)
        with self.assertRaises(ValidationError):
            Catalog.model_validate(data)


class CheckLinksTest(unittest.TestCase):
    def test_classify_status(self):
        for status in [200, 204, 301, 302]:
            self.assertEqual(check_links.classify_status(status), "ok")
        for status in [403, 429, None]:
            self.assertEqual(check_links.classify_status(status), "blocked")
        for status in [400, 404, 410, 500, 503]:
            self.assertEqual(check_links.classify_status(status), "failed")

    def test_recorded_catalog_links_have_no_failures(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        catalog = load_catalog()
        entries = [(e.payload.id, e.provenance.source_url) for e in catalog.entries]
        results = check_links.check_catalog(entries, check_links.fixture_fetcher(fixture))
        verdicts = {item["verdict"] for item in results}
        self.assertFalse([item for item in results if item["verdict"] == "failed"])
        self.assertIn("ok", verdicts)
        self.assertIn("blocked", verdicts)

    def test_network_failure_reported_as_failed(self):
        results = check_links.check_catalog(
            [("missing", "https://example.gov/404")],
            lambda url: 404,
        )
        self.assertEqual(results[0]["verdict"], "failed")

    def test_cli_fixture_and_offline_skip(self):
        fixture_run = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "check_links.py"), "--fixture", str(FIXTURE)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(fixture_run.returncode, 0, fixture_run.stderr)
        self.assertIn("-- OK:", fixture_run.stdout)
        self.assertIn("-- BLOCKED:", fixture_run.stdout)

        env = dict(os.environ)
        env["RUN_CHECKS_OFFLINE"] = "1"
        offline_run = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "check_links.py")],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(offline_run.returncode, 0, offline_run.stderr)
        self.assertIn("SKIP", offline_run.stdout)

    def test_validate_data_script_accepts_catalog(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "validate_data.py")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("-- OK:", result.stdout)


if __name__ == "__main__":
    unittest.main()
