"""Aviso cuando cambia el documento oficial de una norma ya publicada (#77)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import main, status, storage
from app.catalog import load_catalog
from scripts import check_links

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "catalog_documents.json"
CHANGED_URL = "https://eur-lex.europa.eu/eli/reg_impl/2022/1426/oj"
NORM_ID = "eu-reg-2022-1426"
CHECKED_AT = "2027-01-02T08:00:00+00:00"


def fixture_fetcher(catalog, override):
    """Return the published evidence_hash except for the URLs in the recorded fixture."""
    hashes = {entry.provenance.source_url: entry.provenance.evidence_hash for entry in catalog.entries}

    def fetch(url):
        if url in override:
            return override[url]["status"], override[url]["evidence_hash"]
        return 200, hashes.get(url)

    return fetch


class AvisoCambioDocumentoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db_path = str(Path(tmp.name) / "aviso.sqlite")
        self.conn = storage.connect(self.db_path)
        self.addCleanup(self.conn.close)

    def test_changed_document_alerts_and_keeps_previous_provenance(self):
        catalog = load_catalog()
        override = json.loads(FIXTURE.read_text(encoding="utf-8"))
        urls = {entry.provenance.source_url for entry in catalog.entries}
        self.assertIn(CHANGED_URL, urls)
        entry = next(e for e in catalog.entries if e.payload.id == NORM_ID)
        old_hash, old_verified = entry.provenance.evidence_hash, entry.provenance.verified_at
        new_hash = override[CHANGED_URL]["evidence_hash"]
        self.assertNotEqual(new_hash, old_hash)

        results = check_links.check_documents(
            self.conn, catalog, fixture_fetcher(catalog, override), checked_at=CHECKED_AT
        )
        changed = next(item for item in results if item["id"] == NORM_ID)
        self.assertEqual(changed["verdict"], "changed")

        history = storage.source_check_history(self.conn, CHANGED_URL)
        self.assertEqual(len(history), 1)
        alert = history[-1]["details"]["document_change"]
        self.assertEqual(alert["norm"], NORM_ID)
        self.assertEqual(alert["previous_evidence_hash"], old_hash)
        self.assertEqual(alert["new_evidence_hash"], new_hash)
        self.assertEqual(alert["previous_verified_at"], old_verified)
        self.assertEqual(history[-1]["checked_at"], CHECKED_AT)

        surviving = next(e for e in load_catalog().entries if e.payload.id == NORM_ID).provenance
        self.assertEqual(surviving.evidence_hash, old_hash)
        self.assertEqual(surviving.verified_at, old_verified)

    def test_broken_link_alerts_down_reusing_source_checks(self):
        catalog = load_catalog()
        override = {CHANGED_URL: {"status": 404, "evidence_hash": None}}
        check_links.check_documents(self.conn, catalog, fixture_fetcher(catalog, override), checked_at=CHECKED_AT)
        checks = storage.latest_source_checks(self.conn)
        self.assertFalse(checks[CHANGED_URL]["ok"])
        self.assertIn("404", checks[CHANGED_URL]["error"])

        payload = status.build_status(self.conn, catalog)
        source = next(item for item in payload["sources"] if item["url"] == CHANGED_URL)
        self.assertEqual(source["state"], "down")
        alert = next(item for item in payload["alerts"] if item["source"] == source["id"])
        self.assertEqual(alert["type"], "down")

    def test_status_json_includes_changed_document_alert_with_affected_norm(self):
        catalog = load_catalog()
        override = json.loads(FIXTURE.read_text(encoding="utf-8"))
        entry = next(e for e in catalog.entries if e.payload.id == NORM_ID)
        old_hash = entry.provenance.evidence_hash
        new_hash = override[CHANGED_URL]["evidence_hash"]
        check_links.check_documents(self.conn, catalog, fixture_fetcher(catalog, override), checked_at=CHECKED_AT)

        def override_conn():
            conn = storage.connect(self.db_path)
            try:
                yield conn
            finally:
                conn.close()

        main.app.dependency_overrides[main.get_conn] = override_conn
        self.addCleanup(main.app.dependency_overrides.clear)
        client = TestClient(main.app)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)

        for path in ("/status.json", "/estado.json"):
            response = client.get(path)
            self.assertEqual(response.status_code, 200, path)
            payload = response.json()
            self.assertEqual(payload["status"], "alert")
            source = next(item for item in payload["sources"] if item["url"] == CHANGED_URL)
            self.assertEqual(source["state"], "changed")
            alert = next(item for item in payload["alerts"] if item["type"] == "changed")
            self.assertEqual(alert["norm"], NORM_ID)
            self.assertEqual(alert["detected_at"], CHECKED_AT)
            self.assertEqual(alert["previous_evidence_hash"], old_hash)
            self.assertEqual(alert["new_evidence_hash"], new_hash)


if __name__ == "__main__":
    unittest.main()
