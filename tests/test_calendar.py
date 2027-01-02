import json
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app import main, storage
from app.calendar import (
    DEFAULT_CALENDAR_PATH,
    HitoCalendario,
    cargar_calendario,
    rango_fechas,
    resolver_rango,
)

TABLE_RE = re.compile(r"<table>(.*?)</table>", re.DOTALL)
SCRIPT_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


class CalendarDatasetTest(unittest.TestCase):
    def test_dataset_has_six_milestones_with_required_fields_and_dates(self):
        hitos = cargar_calendario(DEFAULT_CALENDAR_PATH)
        self.assertEqual(len(hitos), 6)
        for hito in hitos:
            self.assertTrue(hito.titulo)
            self.assertTrue(hito.fecha or hito.fecha_aprox)
            self.assertTrue(hito.region)
            self.assertIn(hito.estado, ("confirmado", "previsto"))
            self.assertTrue(hito.fuente.startswith("https://"))
            self.assertTrue(hito.catalogo_id)
        titles = " ".join(hito.titulo for hito in hitos)
        for expected in ("GB 44721-2026", "Reino Unido", "UNECE", "GTR ADS", "DGT ES-AV", "Japón", "EEUU"):
            self.assertIn(expected, titles)

    def test_milestones_are_sorted_by_resolved_start_date(self):
        hitos = cargar_calendario(DEFAULT_CALENDAR_PATH)
        starts = [rango_fechas(hito)[0] for hito in hitos]
        self.assertEqual(starts, sorted(starts))
        china = next(hito for hito in hitos if "GB 44721-2026" in hito.titulo)
        self.assertEqual(china.fecha, "2027-07-01")
        self.assertEqual(rango_fechas(china), (date(2027, 7, 1), date(2027, 7, 1)))
        uncee = next(hito for hito in hitos if "UNECE" in hito.titulo)
        self.assertEqual(uncee.estado, "confirmado")
        self.assertEqual(rango_fechas(uncee), (date(2026, 6, 24), date(2026, 6, 24)))

    def test_approximate_dates_resolve_to_ranges(self):
        self.assertEqual(
            resolver_rango(None, "2.º semestre 2027"),
            (date(2027, 7, 1), date(2027, 12, 31)),
        )
        self.assertEqual(
            resolver_rango(None, "2027"),
            (date(2027, 1, 1), date(2027, 12, 31)),
        )
        with self.assertRaises(ValueError):
            HitoCalendario.model_validate(
                {
                    "titulo": "Sin fecha",
                    "titulo_en": "No date",
                    "fecha": "2027-01-01",
                    "fecha_aprox": "2027",
                    "region": "China",
                    "estado": "previsto",
                    "fuente": "https://example.gob/",
                    "resumen_es": "Resumen",
                    "resumen_en": "Summary",
                }
            )
        with self.assertRaises(ValueError):
            resolver_rango(None, "segundo semestre")

    def test_invalid_url_and_region_set_rejected(self):
        with self.assertRaises(ValueError):
            HitoCalendario.model_validate(
                {
                    "titulo": "Hito",
                    "titulo_en": "Milestone",
                    "fecha": "2027-01-01",
                    "region": "China",
                    "estado": "previsto",
                    "fuente": "http://example.gob/",
                    "resumen_es": "Resumen",
                    "resumen_en": "Summary",
                }
            )
        raw = json.loads(DEFAULT_CALENDAR_PATH.read_text(encoding="utf-8"))
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        self.addCleanup(Path(tmp.name).unlink)
        json.dump(raw[:-1], tmp)
        tmp.close()
        with self.assertRaises(ValueError):
            cargar_calendario(tmp.name)


class CalendarRoutesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = str(Path(tmp.name) / "calendar.sqlite")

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

    def _assert_calendar_page(self, path, lang, titles, summaries, uk_name):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn(f'lang="{lang}"', response.text)
        for title in titles:
            self.assertIn(title, response.text)
        for summary in summaries:
            self.assertIn(summary, response.text)
        blocks = SCRIPT_RE.findall(response.text)
        self.assertEqual(len(blocks), 1)
        events = json.loads(blocks[0])
        self.assertEqual(len(events), 6)
        for event in events:
            self.assertEqual(event["@type"], "Event")
            self.assertEqual(event["@context"], "https://schema.org")
            self.assertTrue(event["name"])
            self.assertTrue(event["description"])
            self.assertRegex(event["startDate"], r"^20\d{2}-\d{2}-\d{2}$")
            self.assertRegex(event["endDate"], r"^20\d{2}-\d{2}-\d{2}$")
            self.assertLessEqual(event["startDate"], event["endDate"])
            self.assertTrue(event["url"].startswith("https://"))
        self.assertEqual(
            {event["name"] for event in events},
            set(titles),
        )
        china = next(event for event in events if "GB 44721-2026" in event["name"])
        self.assertEqual(china["startDate"], "2027-07-01")
        self.assertEqual(china["endDate"], "2027-07-01")
        uk = next(event for event in events if event["name"] == uk_name)
        self.assertEqual((uk["startDate"], uk["endDate"]), ("2027-07-01", "2027-12-31"))
        uncee = next(event for event in events if "UNECE" in event["name"])
        self.assertEqual((uncee["startDate"], uncee["endDate"]), ("2026-06-24", "2026-06-24"))

    def test_spanish_calendar_route(self):
        hitos = cargar_calendario(DEFAULT_CALENDAR_PATH)
        titles = [hito.titulo for hito in hitos]
        summaries = [hito.resumen_es for hito in hitos]
        self._assert_calendar_page("/es/2027/", "es", titles, summaries, "Reino Unido: marco L4")
        for text in ("GB 44721-2026", "Reino Unido", "UNECE", "GTR ADS", "DGT ES-AV", "Japón", "EEUU"):
            response = self.client.get("/es/2027/")
            self.assertIn(text, response.text)

    def test_calendar_dates_use_language_format_and_ranges(self):
        es = self.client.get("/es/2027/").text
        self.assertIn("24/06/2026", es)
        self.assertIn("de 01/07/2027 a 31/12/2027", es)
        en = self.client.get("/en/2027/").text
        self.assertIn("24 Jun 2026", en)
        self.assertIn("from 1 Jul 2027 to 31 Dec 2027", en)
        es_table = TABLE_RE.search(es).group(1)
        self.assertNotIn("2026-06-24", es_table)

    def test_unverified_milestones_render_as_unconfirmed(self):
        es = self.client.get("/es/2027/").text
        en = self.client.get("/en/2027/").text
        self.assertIn("sin confirmar", es)
        self.assertIn("unconfirmed", en)

    def test_calendar_styles_come_from_shared_stylesheet(self):
        from app import marco

        link = f'<link rel="stylesheet" href="{marco.STYLESHEET}">'
        for path in ("/es/2027/", "/en/2027/"):
            html = self.client.get(path).text
            self.assertIn(link, html, path)
            self.assertNotIn("<style", html, path)
        css = self.client.get(marco.STYLESHEET)
        self.assertEqual(css.status_code, 200)
        self.assertIn("text/css", css.headers["content-type"])
        for token in (".table-wrap", ".stack .cell-label", "@media (max-width: 760px)"):
            self.assertIn(token, css.text, token)

    def test_english_calendar_route(self):
        hitos = cargar_calendario(DEFAULT_CALENDAR_PATH)
        titles = [hito.titulo_en for hito in hitos]
        summaries = [hito.resumen_en for hito in hitos]
        self._assert_calendar_page("/en/2027/", "en", titles, summaries, "United Kingdom: L4 framework")
        response = self.client.get("/en/2027/")
        self.assertIn("2027 regulatory calendar", response.text)
        self.assertIn("https://schema.org", response.text)


if __name__ == "__main__":
    unittest.main()
