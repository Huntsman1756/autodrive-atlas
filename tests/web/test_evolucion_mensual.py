import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import main, storage  # noqa: E402


class EvolucionMensualTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = str(Path(tmp.name) / "accidents.sqlite")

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
        reports = json.loads(
            (ROOT / "tests" / "fixtures" / "nhtsa_sgo_reports.json").read_text(encoding="utf-8")
        )
        provenance = {
            "source_url": main.collector.NHTSA_SGO_URLS[0],
            "authority": "NHTSA",
            "verified_at": "2026-12-31",
            "license": "public-domain",
            "evidence_hash": "a" * 64,
        }
        conn = storage.connect(db_path)
        try:
            for group in main.collector.deduplicate_reports(reports):
                for report in group["reports"]:
                    storage.save_report(
                        conn,
                        {"kind": main.REPORT_KIND, "payload": report, "provenance": provenance},
                    )
        finally:
            conn.close()

    @staticmethod
    def _totals(html: str) -> dict[str, int]:
        adas = re.search(r"<strong>(\d+)</strong>(?: incidentes)? con conducción asistida", html)
        ads = re.search(r"<strong>(\d+)</strong>(?: incidentes)? con conducción autónoma", html)
        return {
            "ADAS": int(adas.group(1)) if adas else 0,
            "ADS": int(ads.group(1)) if ads else 0,
        }

    def test_chart_and_table_render_from_real_fixture(self):
        html = self.client.get("/es/accidentes/").text
        self.assertIn("Evolución mensual de accidentes", html)
        self.assertIn('<svg class="accidents-chart"', html)
        # Two monthly rows (2026-01 and 2026-02) with an ADAS and an ADS bar each.
        self.assertEqual(html.count("<rect "), 4)
        self.assertIn("enero de 2026", html)
        self.assertIn("febrero de 2026", html)
        self.assertEqual(self._totals(html), {"ADAS": 2, "ADS": 1})

    def test_csv_download_header_and_sum_matches_page_total(self):
        html = self.client.get("/es/accidentes/").text
        response = self.client.get("/data/accidentes.csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.headers["content-type"])
        lines = response.text.strip().splitlines()
        self.assertEqual(lines[0], "mes,nivel,incidentes")
        sums = {"ADAS": 0, "ADS": 0}
        for line in lines[1:]:
            month, level, count = line.split(",")
            self.assertRegex(month, r"^\d{4}-\d{2}$")
            sums[level] += int(count)
        totals = self._totals(html)
        self.assertEqual(sums, totals)
        self.assertEqual(sum(sums.values()), sum(totals.values()))

    def test_filtered_page_is_coherent_with_unfiltered(self):
        full = self.client.get("/es/accidentes/").text
        filtered = self.client.get("/es/accidentes?nivel=ads")
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(self._totals(filtered.text), {"ADAS": 0, "ADS": self._totals(full)["ADS"]})
        self.assertEqual(filtered.text.count('<th scope="col">'), 2)
        self.assertIn('<th scope="col">Conducción autónoma (ADS)</th>', filtered.text)
        csv_lines = self.client.get("/data/accidentes.csv?nivel=ads").text.strip().splitlines()
        self.assertTrue(all(",ADS," in line for line in csv_lines[1:]))
        self.assertEqual(
            sum(int(line.split(",")[2]) for line in csv_lines[1:]), self._totals(full)["ADS"]
        )

    def test_level_filter_hides_other_level_in_table_and_chart_es_and_en(self):
        cases = (
            ("/es/accidentes/", "/es/accidentes/?nivel=ads", "Conducción asistida (ADAS)", "Conducción autónoma (ADS)", "var(--cat-1)", "var(--cat-2)"),
            ("/es/accidentes/", "/es/accidentes/?nivel=adas", "Conducción asistida (ADAS)", "Conducción autónoma (ADS)", "var(--cat-2)", "var(--cat-1)"),
            ("/en/accidents/", "/en/accidents/?nivel=ads", "Assisted driving (ADAS)", "Autonomous driving (ADS)", "var(--cat-1)", "var(--cat-2)"),
            ("/en/accidents/", "/en/accidents/?nivel=adas", "Assisted driving (ADAS)", "Autonomous driving (ADS)", "var(--cat-2)", "var(--cat-1)"),
        )
        for full_path, filtered_path, adas_label, ads_label, hidden_fill, shown_fill in cases:
            with self.subTest(path=filtered_path):
                full = self.client.get(full_path)
                filtered = self.client.get(filtered_path)
                self.assertEqual(filtered.status_code, 200)
                self.assertEqual(full.text.count("<rect "), 4)
                self.assertEqual(filtered.text.count("<rect "), 2)
                self.assertIn(f'<g fill="{shown_fill}">', filtered.text)
                self.assertNotIn(f'<g fill="{hidden_fill}">', filtered.text)
                hidden_label = adas_label if hidden_fill == "var(--cat-1)" else ads_label
                shown_label = ads_label if hidden_fill == "var(--cat-1)" else adas_label
                self.assertIn(f'<th scope="col">{shown_label}</th>', filtered.text)
                self.assertNotIn(f'<th scope="col">{hidden_label}</th>', filtered.text)
                self.assertIn(f"<title>{shown_label}</title>", filtered.text)
                self.assertNotIn(f"<title>{hidden_label}</title>", filtered.text)

    def test_csv_level_filter_keeps_only_requested_level_rows(self):
        for level in ("ads", "adas"):
            with self.subTest(level=level):
                response = self.client.get(f"/data/accidentes.csv?nivel={level}")
                self.assertEqual(response.status_code, 200)
                lines = response.text.strip().splitlines()
                self.assertEqual(lines[0], "mes,nivel,incidentes")
                self.assertTrue(lines[1:])
                self.assertTrue(all(line.split(",")[1] == level.upper() for line in lines[1:]))

    def test_accidents_page_responds_under_1_5_seconds(self):
        start = time.perf_counter()
        response = self.client.get("/es/accidentes/")
        elapsed = time.perf_counter() - start
        self.assertEqual(response.status_code, 200)
        self.assertLess(elapsed, 1.5)


if __name__ == "__main__":
    unittest.main()
