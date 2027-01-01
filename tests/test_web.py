import json
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from fastapi.testclient import TestClient

from app import main, share, storage, web
from app.catalog import DEFAULT_CATALOG_PATH, CatalogEntry
from app.map_data import DEFAULT_MAP_PATH, DEFAULT_WORLD_ATLAS_PATH, cargar_paises, cargar_topojson

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "catalog_links.json"


def monthly_fixture(count: int) -> dict:
    records = [
        {"payload": {"Incident Date": "2026-02-10", "Same Incident ID": f"TEST-{i}"}}
        for i in range(count)
    ]
    return share.monthly_figure(records, today=date(2026, 3, 1))


class WebSpanishPagesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = str(Path(tmp.name) / "web.sqlite")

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

    def test_home_renders_catalog_summary_in_spanish(self):
        response = self.client.get("/es/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn('lang="es"', response.text)
        self.assertIn("¿Puede conducir solo un coche hoy en mi país?", response.text)
        catalog = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
        self.assertIn(f"Elementos del catálogo: <strong>{len(catalog['entries'])}</strong>", response.text)
        first = catalog["entries"][0]
        self.assertIn(first["payload"]["id"], response.text)
        self.assertIn(first["payload"]["summary_es"], response.text)
        self.assertIn(first["payload"]["summary"], self.client.get("/en/").text)

    def test_monthly_figure_is_written_in_spanish_without_iso_month(self):
        catalog = web.load_catalog(DEFAULT_CATALOG_PATH)
        html = web.render_home(catalog, "es", monthly=monthly_fixture(3))
        self.assertIn("En febrero de 2026, la NHTSA registró 3 incidentes", html)
        self.assertNotIn("incident.", html)
        self.assertNotIn("2026-02,", html)
        singular = web.render_home(catalog, "es", monthly=monthly_fixture(1))
        self.assertIn("1 incidente de", singular)

    def test_empty_region_shows_neutral_dash_instead_of_not_allowed(self):
        payload = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
        payload["entries"] = [e for e in payload["entries"] if e["payload"]["region"] != "asia"]
        catalog = web.Catalog.model_construct(
            catalog_version=payload["catalog_version"],
            entries=tuple(CatalogEntry.model_validate(e) for e in payload["entries"]),
        )
        for lang, label, forbidden in (
            ("es", "Asia", "Norma en vigor"),
            ("en", "Asia", "Rules in force"),
        ):
            html = web.render_home(catalog, lang, monthly=None)
            row = re.search(
                rf'<tr><th scope="row">{label}</th>.*?</tr>', html, re.S
            )
            self.assertIsNotNone(row, lang)
            self.assertNotIn(forbidden, row.group(0))
            self.assertIn('chip neutral">—', row.group(0))

    def row(self, html, name):
        match = re.search(rf'<tr><th scope="row">{name}</th>.*?</tr>', html, re.S)
        self.assertIsNotNone(match, name)
        return match.group(0)

    def test_each_country_gets_the_answer_its_rules_support(self):
        html = self.client.get("/es/").text
        for country, answer in (
            ("España", "Solo en pruebas"),
            ("Alemania", "Norma en vigor, con condiciones"),
            ("China", "Norma aprobada, aún sin aplicar"),
            ("Reino Unido", "Hay ley, pero ningún coche autorizado"),
        ):
            self.assertIn(answer, self.row(html, country))

    def test_crash_reporting_order_is_not_shown_as_a_permission(self):
        html = self.client.get("/es/").text
        self.assertNotIn("L2", self.row(html, "California"))
        self.assertNotIn("L5", self.row(html, "California"))
        self.assertIn('id="us-federal-nhtsa-sgo-2021-01"', html)
        catalog = web.load_catalog(DEFAULT_CATALOG_PATH)
        federal = tuple(e for e in catalog.entries if e.payload.jurisdiction == "US-FED")
        rows = web._region_rows(federal, "us", web.TEXT["es"])
        self.assertNotIn("Norma en vigor", rows)

    def test_unverified_record_is_unconfirmed_and_has_no_verified_seal(self):
        payload = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
        entry = next(e for e in payload["entries"] if e["payload"]["id"] == "de-afgbv")
        entry["provenance"]["verificado"] = False
        html = web.render_home(web.Catalog.model_validate(payload), "es")
        self.assertIn("Sin confirmar", self.row(html, "Alemania"))
        item = re.search(r'<li id="de-afgbv">.*?</li>', html, re.S).group(0)
        self.assertNotIn("Fuente oficial verificada", item)

    def test_status_page_renders_source_status_and_update_date(self):
        window = json.loads(FIXTURE.read_text(encoding="utf-8"))
        catalog = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
        included = [e for e in catalog["entries"] if e["provenance"]["source_url"] in window]
        self.assertTrue(included)
        updated = included[0]["provenance"]["verified_at"]
        response = self.client.get("/es/estado/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('lang="es"', response.text)
        self.assertIn("Estado general:", response.text)
        self.assertIn(updated, response.text)
        self.assertIn("Actualizado:", response.text)


    def test_english_pages_sitemap_llms_and_reciprocal_hreflang_end_to_end(self):
        es = self.client.get("/es/")
        self.assertEqual(es.status_code, 200)
        self.assertIn('lang="es"', es.text)
        self.assertIn("¿Puede conducir solo un coche hoy en mi país?", es.text)
        self.assertIn(f'<link rel="alternate" hreflang="es" href="{web.BASE_URL}/es/">', es.text)
        self.assertIn(f'<link rel="alternate" hreflang="en" href="{web.BASE_URL}/en/">', es.text)

        en = self.client.get("/en/")
        self.assertEqual(en.status_code, 200)
        self.assertIn('lang="en"', en.text)
        self.assertIn("Can a car drive itself in my country today?", en.text)
        self.assertIn(f'<link rel="alternate" hreflang="es" href="{web.BASE_URL}/es/">', en.text)
        self.assertIn(f'<link rel="alternate" hreflang="en" href="{web.BASE_URL}/en/">', en.text)

        en_status = self.client.get("/en/estado/")
        self.assertEqual(en_status.status_code, 200)
        self.assertIn('lang="en"', en_status.text)
        self.assertIn("Overall status:", en_status.text)
        self.assertIn(f'<link rel="alternate" hreflang="es" href="{web.BASE_URL}/es/estado/">', en_status.text)

        sitemap = self.client.get("/sitemap.xml")
        self.assertEqual(sitemap.status_code, 200)
        root = ET.fromstring(sitemap.text)
        namespace = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = {node.text for node in root.findall("s:url/s:loc", namespace)}
        expected = {
            f"{web.BASE_URL}{path}"
            for path in (
                "/es/",
                "/en/",
                "/es/estado/",
                "/en/estado/",
                "/es/2027/",
                "/en/2027/",
                "/es/comparador/",
                "/en/comparator/",
                "/es/mapa/",
                "/en/map/",
            )
        }
        self.assertEqual(locs, expected)

        llms = self.client.get("/llms.txt")
        self.assertEqual(llms.status_code, 200)
        self.assertIn("# AutoDrive Atlas", llms.text)
        for url in expected:
            self.assertIn(url, llms.text)

    def test_map_pages_embed_country_data_and_local_topojson(self):
        for path, lang, title, robotaxi, china in (
            ("/es/mapa/", "es", "Mapa del robotaxi y de la conducción autónoma por país", "Sí", "China"),
            ("/en/map/", "en", "Robotaxi and self-driving map by country", "Yes", "China"),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn(f'lang="{lang}"', response.text)
            self.assertIn(title, response.text)
            block = re.search(
                r'<script type="application/json" id="map-countries">(.*?)</script>',
                response.text,
                re.S,
            )
            self.assertIsNotNone(block, path)
            paises = json.loads(block.group(1))
            by_iso = {pais["iso"]: pais for pais in paises}
            self.assertTrue(by_iso["CN"]["robotaxi_comercial"])
            self.assertFalse(by_iso["GB"]["robotaxi_comercial"])
            self.assertEqual(by_iso["GB"]["nivel"], "L3")
            row = re.search(rf'<tr><th scope="row">{china}</th>(.*?)</tr>', response.text, re.S)
            self.assertIsNotNone(row, path)
            self.assertIn(f"<td>{robotaxi}</td>", row.group(0))
            self.assertNotIn("cdn.", response.text.lower())

        topo = self.client.get(web.TOPOJSON_PATH)
        self.assertEqual(topo.status_code, 200)
        self.assertEqual(topo.text, DEFAULT_WORLD_ATLAS_PATH.read_text(encoding="utf-8"))
        self.assertTrue(cargar_topojson(DEFAULT_WORLD_ATLAS_PATH))

    def test_map_page_renders_svg_and_accessible_table_end_to_end(self):
        geometrias = cargar_topojson(DEFAULT_WORLD_ATLAS_PATH)
        for path, header, countries in (
            (
                "/es/mapa/",
                "Nivel legal",
                (("Estados Unidos", "L4"), ("España", "L2+"), ("China", "L4")),
            ),
            (
                "/en/map/",
                "Legal level",
                (("United States", "L4"), ("Spain", "L2+"), ("China", "L4")),
            ),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            html = response.text
            self.assertIn("<svg", html)
            self.assertIn('viewBox="0 0 720 360"', html)
            self.assertEqual(html.count("<path"), len(geometrias))
            spain = "España" if "es" in path else "Spain"
            self.assertRegex(html, rf'<path[^>]*aria-label="{spain}"[^>]*><title>{spain}</title>')
            self.assertRegex(html, r'<path[^>]*aria-label="China"[^>]*><title>China</title>')
            self.assertIn("<caption", html)
            self.assertIn(header, html)
            for name, level in countries:
                row = re.search(rf'<tr><th scope="row">{name}</th>(.*?)</tr>', html, re.S)
                self.assertIsNotNone(row, f"{path} {name}")
                self.assertIn(f"<td>{level}</td>", row.group(1))
                self.assertIn('href="https://', row.group(1))
            for column in ("Robotaxi", "Responsable legal" if "es" in path else "Responsible party"):
                self.assertIn(column, html)
            # No third-party requests: only our own URLs and the dataset's official sources.
            allowed_hosts = {urlparse(web.BASE_URL).netloc} | {
                urlparse(pais.fuente_oficial).netloc for pais in cargar_paises(DEFAULT_MAP_PATH)
            }
            for url in re.findall(r'(?:href|src)="(https?://[^"]+)"', html):
                self.assertIn(urlparse(url).netloc, allowed_hosts, url)
            self.assertNotIn("googleapis", html.lower())
            self.assertNotIn("<script src", html)
            self.assertNotIn("@import", html)

    def test_home_links_to_map_calendar_and_comparator_in_both_languages(self):
        for path, links in (
            ("/es/", ("/es/mapa/", "/es/2027/", "/es/comparador/")),
            ("/en/", ("/en/map/", "/en/2027/", "/en/comparator/")),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            for link in links:
                self.assertIn(f'href="{link}"', response.text)


class HomeLayoutTest(unittest.TestCase):
    def test_home_has_no_horizontal_scroll_at_390(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            self.skipTest(f"playwright not installed: {exc}")
        html = web.render_home(
            web.load_catalog(DEFAULT_CATALOG_PATH),
            "es",
            monthly=monthly_fixture(3),
        )
        pw = None
        browser = None
        try:
            pw = sync_playwright().start()
            browser = pw.chromium.launch()
        except Exception as exc:
            if pw is not None:
                pw.stop()
            self.skipTest(f"browser unavailable: {exc}")
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_content(html)
            scroll_width = page.evaluate("document.documentElement.scrollWidth")
            inner_width = page.evaluate("window.innerWidth")
            self.assertLessEqual(scroll_width, inner_width)
        finally:
            browser.close()
            pw.stop()


if __name__ == "__main__":
    unittest.main()
