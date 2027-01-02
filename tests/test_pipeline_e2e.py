import csv
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app import main, storage, web

FIXTURE = Path(__file__).parent / "fixtures" / "nhtsa_sgo_reports.json"
URLS = (
    "https://static.nhtsa.gov/odi/ffdd/sgo-2021-01/SGO-2021-01_Incident_Reports_ADS.csv",
    "https://static.nhtsa.gov/odi/ffdd/sgo-2021-01/SGO-2021-01_Incident_Reports_ADAS.csv",
)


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


class PipelineE2ETest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = storage.connect(str(Path(self.tmp.name) / "e2e.sqlite"))
        self.addCleanup(self.conn.close)

    def update(self, reports):
        body = to_csv(reports).encode("utf-8")
        transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))
        with httpx.Client(transport=transport) as client:
            return main.update_accidents(self.conn, client=client, urls=URLS)

    def stored_by_report_id(self):
        return {row["report_id"]: row for row in storage.list_records(self.conn) if row["report_id"]}

    def fixture_reports(self):
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_successful_fetch_records_ok_checks_for_every_source_url(self):
        self.update(self.fixture_reports())
        checks = storage.latest_source_checks(self.conn)
        self.assertEqual(sorted(checks), sorted(URLS))
        self.assertTrue(all(check["ok"] for check in checks.values()))
        self.assertTrue(all(check["checked_at"] for check in checks.values()))

    def test_failed_fetch_records_down_checks_and_raises(self):
        transport = httpx.MockTransport(lambda request: httpx.Response(503))
        with httpx.Client(transport=transport) as client:
            with self.assertRaises(httpx.HTTPStatusError):
                main.update_accidents(self.conn, client=client, urls=URLS)
        checks = storage.latest_source_checks(self.conn)
        self.assertEqual(sorted(checks), sorted(URLS))
        for check in checks.values():
            self.assertFalse(check["ok"])
            self.assertIn("503", check["error"])

    def test_entry_collector_storage_dedupes_and_groups(self):
        result = self.update(self.fixture_reports())
        self.assertEqual(result["stored"], 3)

        rows = storage.list_records(self.conn)
        by_id = self.stored_by_report_id()
        self.assertEqual(sorted(by_id), ["10001", "10002", "10003"])
        self.assertEqual(len(rows), 3)

        versions = {report_id: row["report_version"] for report_id, row in by_id.items()}
        self.assertEqual(versions, {"10001": "2", "10002": "1", "10003": "1"})
        self.assertEqual(by_id["10001"]["payload"]["Final Report"], "True")
        self.assertEqual(by_id["10002"]["payload"]["Final Report"], "")

        grouped = {}
        for row in rows:
            grouped.setdefault(row["same_incident_id"], []).append(row["report_id"])
        self.assertEqual(
            {incident: sorted(ids) for incident, ids in grouped.items()},
            {"INC-900": ["10001", "10002"], "INC-901": ["10003"]},
        )

        for row in rows:
            self.assertEqual(row["kind"], main.REPORT_KIND)
            self.assertEqual(row["provenance"]["authority"], "NHTSA")
            self.assertEqual(row["provenance"]["source_url"], URLS[0])
            self.assertEqual(len(row["provenance"]["evidence_hash"]), 64)

    def test_second_run_with_same_data_keeps_same_stored_state(self):
        self.update(self.fixture_reports())
        first = storage.list_records(self.conn)
        self.update(self.fixture_reports())
        second = storage.list_records(self.conn)
        self.assertEqual(len(second), len(first))
        self.assertEqual(second, first)

    def test_new_version_updates_existing_record_in_place(self):
        self.update(self.fixture_reports())
        before = self.stored_by_report_id()["10003"]
        reports = self.fixture_reports()
        reports.append(
            {
                "Report ID": "10003",
                "Report Version": "2",
                "Same Incident ID": "INC-901",
                "Incident Date": "FEB-2026",
                "Make": "Tesla",
                "Model": "Model Y",
                "Automation System Engaged?": "ADAS",
                "Final Report": True,
            }
        )
        self.update(reports)
        after_rows = storage.list_records(self.conn)
        by_id = self.stored_by_report_id()
        self.assertEqual(len(after_rows), 3)
        self.assertEqual(by_id["10003"]["id"], before["id"])
        self.assertEqual(by_id["10003"]["report_version"], "2")
        self.assertEqual(by_id["10003"]["payload"]["Final Report"], "True")

        self.update(self.fixture_reports())
        by_id = self.stored_by_report_id()
        self.assertEqual(len(storage.list_records(self.conn)), 3)
        self.assertEqual(by_id["10003"]["report_version"], "2")

    def test_real_columns_reach_accidents_page_and_home_month_matches(self):
        reports = self.fixture_reports()
        by_level = {"ADS": [], "ADAS": []}
        for report in reports:
            by_level[report["Automation System Engaged?"]].append(report)
        bodies = {
            URLS[0]: to_csv(by_level["ADS"]).encode("utf-8"),
            URLS[1]: to_csv(by_level["ADAS"]).encode("utf-8"),
        }
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, content=bodies[str(request.url)])
        )
        with httpx.Client(transport=transport) as client:
            main.update_accidents(self.conn, client=client, urls=URLS)
        self.assertEqual(storage.count_records(self.conn), 3)

        def override_conn():
            yield self.conn

        main.app.dependency_overrides[main.get_conn] = override_conn
        self.addCleanup(main.app.dependency_overrides.clear)
        with TestClient(main.app) as client:
            home = client.get("/es/").text
            accidents = client.get("/es/accidentes/").text

        self.assertNotIn("Sin datos todavía", accidents)
        adas = re.search(r"<strong>(\d+)</strong> [^<]*conducción asistida", accidents)
        ads = re.search(r"<strong>(\d+)</strong> [^<]*conducción autónoma", accidents)
        self.assertIsNotNone(adas)
        self.assertIsNotNone(ads)
        self.assertEqual((int(adas.group(1)), int(ads.group(1))), (2, 1))

        home_figure = re.search(r"En febrero de 2026, la NHTSA registró (\d+) incidentes?", home)
        self.assertIsNotNone(home_figure)
        row = re.search(r'<th scope="row">febrero de 2026</th>(.*?)</tr>', accidents, re.DOTALL)
        self.assertIsNotNone(row)
        month_cells = [int(value) for value in re.findall(r">(\d+)</td>", row.group(1))]
        self.assertEqual(sum(month_cells), int(home_figure.group(1)))

    def test_stored_reports_without_the_column_use_their_source_file_level(self):
        provenance = {
            "source_url": URLS[0],
            "authority": "NHTSA",
            "verified_at": "2026-12-31",
            "license": "public-domain",
            "evidence_hash": "a" * 64,
        }
        for number, url in (("1", URLS[0]), ("2", URLS[1])):
            storage.save_report(
                self.conn,
                {
                    "kind": main.REPORT_KIND,
                    "payload": {
                        "Report ID": number,
                        "Report Version": "1",
                        "Same Incident ID": f"OLD-{number}",
                        "Incident Date": "OCT-2026",
                    },
                    "provenance": {**provenance, "source_url": url},
                },
            )
        rows, totals, _ = web._accident_counts(storage.iter_incidents(self.conn))
        self.assertEqual(totals, {"ADAS": 1, "ADS": 1})
        self.assertEqual(rows, [{"month": "2026-10", "adas": 1, "ads": 1}])

    def test_update_command_output_is_served_by_the_map_pages_in_both_languages(self):
        self.assertEqual(self.update(self.fixture_reports())["stored"], 3)

        def override_conn():
            yield self.conn

        main.app.dependency_overrides[main.get_conn] = override_conn
        self.addCleanup(main.app.dependency_overrides.clear)
        with TestClient(main.app) as client:
            for path, title, robotaxi in (
                ("/es/mapa/", "Mapa del robotaxi y de la conducción autónoma por país", "Sí"),
                ("/en/map/", "Robotaxi and self-driving map by country", "Yes"),
            ):
                response = client.get(path)
                self.assertEqual(response.status_code, 200, path)
                self.assertIn("text/html", response.headers["content-type"])
                self.assertIn(title, response.text)
                block = re.search(
                    r'<script type="application/json" id="map-countries">(.*?)</script>',
                    response.text,
                    re.S,
                )
                self.assertIsNotNone(block, path)
                paises = json.loads(block.group(1))
                by_iso = {pais["iso"]: pais for pais in paises}
                self.assertEqual(by_iso["CN"]["nivel"], "L4")
                self.assertTrue(by_iso["CN"]["robotaxi_comercial"])
                self.assertIn("CN", by_iso)
                row = re.search(r'<tr><th scope="row">China</th>(.*?)</tr>', response.text, re.S)
                self.assertIsNotNone(row, path)
                self.assertIn(f"<td>{robotaxi}</td>", row.group(0))
                self.assertIn("<svg", response.text)
                self.assertIn("<path", response.text)
            self.assertEqual(client.get(web.TOPOJSON_PATH).status_code, 200)
            self.assertIn("GB 44721-2026", client.get("/es/2027/").text)
            self.assertIn(
                "Coche particular vs. Robotaxi vs. Transporte público", client.get("/es/comparador/").text
            )


if __name__ == "__main__":
    unittest.main()
