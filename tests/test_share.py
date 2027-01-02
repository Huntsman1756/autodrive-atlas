import csv
import io
import json
import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from app import main, share, storage, web

FIXTURE = Path(__file__).parent / "fixtures" / "share_month.json"
URLS = main.collector.NHTSA_SGO_URLS
TEXTO_NUMBER_RE = re.compile(r"registró (\d+) incidente")


def to_csv(reports):
    fieldnames = []
    for report in reports:
        for key in report:
            if key not in fieldnames:
                fieldnames.append(key)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(reports)
    return buffer.getvalue()


class ShareFigureTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = str(Path(tmp.name) / "share.sqlite")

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
        self.conn = storage.connect(db_path)
        self.addCleanup(self.conn.close)
        self.fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def store(self, reports):
        body = to_csv(reports).encode("utf-8")
        transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))
        with httpx.Client(transport=transport) as client:
            main.update_accidents(self.conn, client=client, urls=URLS)

    def test_fixture_numbers_match_json_text_and_page(self):
        self.store(self.fixture["reports"])
        payload = self.client.get("/compartir.json")
        self.assertEqual(payload.status_code, 200)
        data = payload.json()
        self.assertEqual(sorted(data), ["cifras", "fuente", "mes", "texto", "url"])
        self.assertEqual(data["mes"], self.fixture["esperado"]["mes"])
        self.assertEqual(data["cifras"], self.fixture["esperado"]["cifras"])
        self.assertEqual(data["url"], f"{web.BASE_URL}/compartir/")

        expected = self.fixture["esperado"]["cifras"]["incidentes"]
        self.assertEqual(int(TEXTO_NUMBER_RE.search(data["texto"]).group(1)), expected)

        page = self.client.get("/compartir/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("text/html", page.headers["content-type"])
        self.assertIn(data["texto"], page.text)
        self.assertIn(f"incidentes: <strong>{expected}</strong>", page.text)
        self.assertIn(data["mes"], page.text)
        self.assertIn(main.collector.NHTSA_SGO_URLS[0], page.text)

    def test_open_month_is_never_published(self):
        today = datetime.now(UTC).date()
        open_month = f"{today.year:04d}-{today.month:02d}"
        reports = list(self.fixture["reports"]) + [
            {
                "Report ID": "29999",
                "Report Version": "1",
                "Same Incident ID": "SHARE-OPEN",
                "Incident Date": f"{open_month}-01",
                "Automation System Engaged?": "ADS",
            }
        ]
        self.store(reports)
        data = self.client.get("/compartir.json").json()
        self.assertEqual(data["mes"], self.fixture["esperado"]["mes"])
        self.assertNotIn(open_month, data["texto"])
        page = self.client.get("/compartir/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(self.fixture["esperado"]["mes"], page.text)
        self.assertNotIn(open_month, page.text)

    def test_real_nhtsa_dates_and_half_reported_month(self):
        # NHTSA writes "OCT-2026"; November is still arriving, so October is the figure.
        def row(number, incident, submitted):
            return {
                "payload": {
                    "Report ID": str(number),
                    "Same Incident ID": f"I{number}",
                    "Incident Date": incident,
                    "Report Submission Date": submitted,
                }
            }

        records = [
            row(1, "OCT-2026", "OCT-2026"),
            row(2, "OCT-2026", "NOV-2026"),
            row(3, "NOV-2026", "NOV-2026"),
            row(4, "", "NOV-2026"),
        ]
        figure = share.monthly_figure(records, today=date(2027, 1, 1))
        self.assertEqual(figure, {"mes": "2026-10", "cifras": {"incidentes": 2}})

    def test_figure_does_not_load_whole_reports(self):
        self.store(self.fixture["reports"])
        with mock.patch.object(storage, "list_records", side_effect=AssertionError("loads everything")):
            for path in ("/es/", "/en/", "/compartir/", "/compartir.json"):
                self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_connection_can_move_between_threads(self):
        with ThreadPoolExecutor(1) as pool:
            self.assertEqual(pool.submit(storage.count_records, self.conn).result(), 0)

    def test_records_are_served_in_pages(self):
        self.store(self.fixture["reports"])
        total = storage.count_records(self.conn)
        page = self.client.get("/api/v1/records?limit=2&offset=1").json()
        self.assertEqual((page["total"], len(page["records"])), (total, 2))
        self.assertEqual(page["records"], storage.list_records(self.conn)[1:3])
        self.assertEqual(self.client.get("/api/v1/records?limit=501").status_code, 422)

    def test_texto_has_at_most_280_characters(self):
        self.assertEqual(share.MAX_TEXT_CHARS, 280)
        for month in range(1, 13):
            records = [{"payload": {"Same Incident ID": "X", "Incident Date": f"2026-{month:02d}-10"}}]
            later = date(2027, 1, 1) if month == 12 else date(2026, month + 1, 1)
            data = share.build_share(records, base_url=web.BASE_URL, today=later)
            self.assertIsNotNone(data)
            self.assertLessEqual(len(data["texto"]), 280, data["texto"])


if __name__ == "__main__":
    unittest.main()
