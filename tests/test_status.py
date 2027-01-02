import json
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app import collector, main, marco, status, storage
from app.catalog import DEFAULT_CATALOG_PATH, Catalog

TODAY = date(2026, 1, 15)
FRESH = "2026-01-01"
STALE = "2025-11-01"
ADS_URL = collector.NHTSA_SGO_URLS[0]
ADAS_URL = collector.NHTSA_SGO_URLS[1]


def catalog_with_verified_at(value: str) -> Catalog:
    raw = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
    for entry in raw["entries"]:
        entry["provenance"]["verified_at"] = value
    return Catalog.model_validate(raw)


def source_of(payload, url):
    return next(source for source in payload["sources"] if source["url"] == url)


class BuildStatusTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.conn = storage.connect(str(Path(tmp.name) / "status.sqlite"))
        self.addCleanup(self.conn.close)

    def build(self, verified_at=FRESH, **kwargs):
        return status.build_status(self.conn, catalog_with_verified_at(verified_at), today=TODAY, **kwargs)

    def test_ok_when_every_source_is_fresh(self):
        payload = self.build()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["alerts"], [])
        ads = source_of(payload, ADS_URL)
        self.assertEqual(ads["state"], "ok")
        self.assertEqual(ads["last_verified_at"], FRESH)
        self.assertEqual(ads["days_since_verified"], 14)
        # The ADAS export is not in the catalog and has never been checked: no data, no alert.
        self.assertEqual(source_of(payload, ADAS_URL)["state"], "unknown")

    def test_stale_alert_when_a_source_is_verified_beyond_the_threshold(self):
        payload = self.build(STALE)
        self.assertEqual(payload["status"], "alert")
        alert = next(a for a in payload["alerts"] if a["type"] == "stale")
        self.assertEqual(alert["source"], source_of(payload, ADS_URL)["id"])
        ads = source_of(payload, ADS_URL)
        self.assertEqual(ads["state"], "stale")
        self.assertEqual(ads["days_since_verified"], 75)
        self.assertEqual(payload["fresh_after_days"], 30)

    def test_freshness_threshold_is_configurable(self):
        payload = self.build(STALE, fresh_after_days=365)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["alerts"], [])

    def test_down_alert_when_the_last_collector_check_failed(self):
        storage.record_source_check(
            self.conn, ADS_URL, ok=False, error="HTTP 503", checked_at="2026-01-10T00:00:00+00:00"
        )
        payload = self.build()
        ads = source_of(payload, ADS_URL)
        self.assertEqual(ads["state"], "down")
        self.assertEqual(ads["last_check"]["ok"], False)
        self.assertIn("HTTP 503", ads["last_check"]["error"])
        alert = next(a for a in payload["alerts"] if a["type"] == "down")
        self.assertEqual(alert["source"], ads["id"])
        self.assertEqual(payload["status"], "alert")

    def test_successful_check_clears_the_down_alert(self):
        storage.record_source_check(
            self.conn, ADS_URL, ok=False, error="HTTP 503", checked_at="2026-01-10T00:00:00+00:00"
        )
        storage.record_source_check(self.conn, ADS_URL, ok=True, checked_at="2026-01-12T00:00:00+00:00")
        payload = self.build()
        self.assertEqual(source_of(payload, ADS_URL)["state"], "ok")
        self.assertEqual(source_of(payload, ADS_URL)["days_since_verified"], 3)
        self.assertEqual(payload["alerts"], [])

    def test_empty_accident_total_with_stored_reports_is_an_alert(self):
        storage.save_report(
            self.conn,
            {
                "kind": storage.REPORT_KIND,
                "payload": {"Report ID": "1", "Report Version": "1", "Same Incident ID": "INC-1"},
                "provenance": {
                    "source_url": ADS_URL,
                    "authority": "NHTSA",
                    "verified_at": FRESH,
                    "license": "public-domain",
                    "evidence_hash": "0" * 64,
                },
            },
        )
        payload = self.build()
        self.assertEqual(payload["status"], "alert")
        alert = next(a for a in payload["alerts"] if a["type"] == "empty")
        self.assertIn("accidentes", alert["detail"])

    def test_status_page_is_server_rendered_html_without_javascript(self):
        html = status.render_html(self.build())
        self.assertIn("<!doctype html>", html.lower())
        self.assertNotIn("<script", html.lower())
        self.assertIn(ADS_URL, html)
        self.assertIn("Estado", html)

    def test_estado_page_uses_the_shared_frame_and_has_no_page_css(self):
        html = status.render_html(self.build())
        self.assertIn('<header class="cab">', html)
        self.assertIn('<nav class="menu"', html)
        self.assertIn('<footer class="pie">', html)
        self.assertIn(f'<link rel="stylesheet" href="{marco.STYLESHEET}">', html)
        self.assertNotIn("<style", html)
        self.assertIn("<h1>Estado de las fuentes</h1>", html)
        # Los estados y las fechas se escriben en español, sin ISO a la vista.
        self.assertIn("correcto", html)
        self.assertIn('<time datetime="2026-01-01">01/01/2026</time>', html)
        self.assertIsNone(re.search(r">\s*\d{4}-\d{2}-\d{2}", html))

    def test_state_and_authority_labels_are_complete_in_both_languages(self):
        self.assertEqual(set(status.STATE_LABELS["es"]), set(status.STATE_LABELS["en"]))
        for state in ("ok", "stale", "down", "changed", "unknown"):
            self.assertNotEqual(
                status.STATE_LABELS["es"][state], status.STATE_LABELS["en"][state], state
            )
        self.assertEqual(status.authority_label("DGT (Spain)", "es"), "DGT (España)")
        self.assertEqual(status.authority_label("DGT (Spain)", "en"), "DGT (Spain)")
        self.assertEqual(status.authority_label("California DMV", "es"), "California DMV")


class EstadoEndpointTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = str(Path(tmp.name) / "api.sqlite")
        self.db_path = db_path

        def override_conn():
            conn = storage.connect(db_path)
            try:
                yield conn
            finally:
                conn.close()

        main.app.dependency_overrides[main.get_conn] = override_conn
        self.client = TestClient(main.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.addCleanup(main.app.dependency_overrides.clear)

    def test_estado_json_publishes_sources_and_alerts(self):
        response = self.client.get("/estado.json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/json", response.headers["content-type"])
        payload = response.json()
        self.assertIn(payload["status"], {"ok", "alert"})
        self.assertGreaterEqual(len(payload["sources"]), len(collector.NHTSA_SGO_URLS))
        urls = {source["url"] for source in payload["sources"]}
        self.assertTrue({ADS_URL, ADAS_URL} <= urls)
        for source in payload["sources"]:
            self.assertIn(source["state"], {"ok", "stale", "down", "unknown"})

    def test_estado_page_is_html_and_lists_the_sources(self):
        response = self.client.get("/estado")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        body = response.text.lower()
        self.assertNotIn("<script", body)
        self.assertIn("estado", body)
        self.assertIn("nhtsa", body)
        self.assertIn(f'<link rel="stylesheet" href="{marco.STYLESHEET}">', response.text)
        self.assertIn('<nav class="menu"', response.text)
        self.assertIn('<footer class="pie">', response.text)

    def test_estado_pages_in_both_languages_use_the_frame(self):
        for path, lang, current, state in (
            ("/es/estado/", "es", "/es/estado/", "correcto"),
            ("/en/estado/", "en", "/en/estado/", "correct"),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            html = response.text
            self.assertIn(f'<html lang="{lang}">', html, path)
            self.assertIn('<header class="cab">', html, path)
            self.assertIn('<nav class="menu"', html, path)
            self.assertIn('<footer class="pie">', html, path)
            self.assertIn(f'<link rel="stylesheet" href="{marco.STYLESHEET}">', html, path)
            self.assertNotIn("<style", html, path)
            self.assertIn(f'<a href="{current}" aria-current="page">', html, path)
            self.assertIn(state, html, path)
            self.assertIn("unverified" if lang == "en" else "sin verificar", html, path)
            self.assertIsNone(re.search(r">\s*\d{4}-\d{2}-\d{2}", html), path)

    def test_estado_json_counts_reports_without_same_incident_id(self):
        conn = storage.connect(self.db_path)
        try:
            for payload in (
                {"Report ID": "1", "Report Version": "1", "Same Incident ID": "INC-1"},
                {"Report ID": "2", "Report Version": "1", "Same Incident ID": ""},
                {"Report ID": "3", "Report Version": "1"},
            ):
                storage.save_report(
                    conn,
                    {
                        "kind": main.REPORT_KIND,
                        "payload": payload,
                        "provenance": {
                            "source_url": ADS_URL,
                            "authority": "NHTSA",
                            "verified_at": FRESH,
                            "license": "public-domain",
                            "evidence_hash": "0" * 64,
                        },
                    },
                )
            storage.save_report(
                conn,
                {
                    "kind": "other_kind",
                    "payload": {"Report ID": "99", "Report Version": "1"},
                    "provenance": {
                        "source_url": ADS_URL,
                        "authority": "NHTSA",
                        "verified_at": FRESH,
                        "license": "public-domain",
                        "evidence_hash": "1" * 64,
                    },
                },
            )
        finally:
            conn.close()
        payload = self.client.get("/estado.json").json()
        self.assertEqual(payload["reports_without_same_incident_id"], 2)


if __name__ == "__main__":
    unittest.main()
