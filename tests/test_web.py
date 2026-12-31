import json
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from fastapi.testclient import TestClient

from app import main, storage, web
from app.catalog import DEFAULT_CATALOG_PATH
from app.map_data import DEFAULT_WORLD_ATLAS_PATH, cargar_topojson

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "catalog_links.json"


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
        self.assertIn("Reportes y estado del catálogo", response.text)
        catalog = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
        self.assertIn(f"Elementos del catálogo: <strong>{len(catalog['entries'])}</strong>", response.text)
        first = catalog["entries"][0]
        self.assertIn(first["payload"]["id"], response.text)
        self.assertIn(first["payload"]["summary"], response.text)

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
        self.assertIn("Reportes y estado del catálogo", es.text)
        self.assertIn(f'<link rel="alternate" hreflang="es" href="{web.BASE_URL}/es/">', es.text)
        self.assertIn(f'<link rel="alternate" hreflang="en" href="{web.BASE_URL}/en/">', es.text)

        en = self.client.get("/en/")
        self.assertEqual(en.status_code, 200)
        self.assertIn('lang="en"', en.text)
        self.assertIn("Reports and catalog status", en.text)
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
        for path, lang, title, robotaxi in (
            ("/es/mapa/", "es", "Mapa del robotaxi y de la conducción autónoma por país", "Sí"),
            ("/en/map/", "en", "Robotaxi and self-driving map by country", "Yes"),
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
            self.assertIn(f">CN<", response.text)
            self.assertIn(f"><td>{robotaxi}</td>", response.text)
            self.assertIn(f'fetch("{web.TOPOJSON_PATH}")', response.text)
            self.assertNotIn("cdn.", response.text.lower())

        topo = self.client.get(web.TOPOJSON_PATH)
        self.assertEqual(topo.status_code, 200)
        self.assertEqual(topo.text, DEFAULT_WORLD_ATLAS_PATH.read_text(encoding="utf-8"))
        self.assertTrue(cargar_topojson(DEFAULT_WORLD_ATLAS_PATH))

    def test_home_links_to_map_calendar_and_comparator_in_both_languages(self):
        for path, links in (
            ("/es/", ("/es/mapa/", "/es/2027/", "/es/comparador/")),
            ("/en/", ("/en/map/", "/en/2027/", "/en/comparator/")),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            for link in links:
                self.assertIn(f'href="{link}"', response.text)


if __name__ == "__main__":
    unittest.main()
