import asyncio
import csv
import io
import json
import re
import tempfile
import unittest
from html import unescape
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi.testclient import TestClient
from starlette.requests import Request

from app import main, marco, share, storage, web
from app.calendar import DEFAULT_CALENDAR_PATH, cargar_calendario
from app.catalog import DEFAULT_CATALOG_PATH, CatalogEntry
from app.comparador import DEFAULT_COMPARADOR_PATH, cargar_comparador
from app.map_data import (
    DEFAULT_MAP_PATH,
    DEFAULT_WORLD_ATLAS_PATH,
    RESPONSABLE_POR_NIVEL,
    ROBOTAXI_LABEL,
    cargar_paises,
    cargar_topojson,
)

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "catalog_links.json"


STYLE_CSS = (ROOT / "app" / "static" / "estilo.css").read_text(encoding="utf-8")


def with_css(html: str) -> str:
    return html.replace(
        f'<link rel="stylesheet" href="{marco.STYLESHEET}">',
        f"<style>{STYLE_CSS}</style>",
    )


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
        self.assertIn("1 incidente con conducción automatizada o asistida", singular)

    def test_empty_region_shows_neutral_dash_instead_of_not_allowed(self):
        payload = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
        payload["entries"] = [e for e in payload["entries"] if e["payload"]["region"] != "asia"]
        catalog = web.Catalog.model_construct(
            catalog_version=payload["catalog_version"],
            entries=tuple(CatalogEntry.model_validate(e) for e in payload["entries"]),
        )
        for lang, forbidden, neutral_label in (
            ("es", "Norma en vigor", "sin dato"),
            ("en", "Rules in force", "no data"),
        ):
            html = web.render_home(catalog, lang, monthly=None)
            asia = re.search(
                r'<tbody><tr class="group"><th scope="rowgroup" colspan="3">Asia</th></tr>(.*?)</tbody>',
                html,
                re.S,
            )
            self.assertIsNotNone(asia, lang)
            self.assertNotIn(forbidden, asia.group(1))
            self.assertEqual(asia.group(1).count(f'chip neutral">{neutral_label}'), 4)
            self.assertEqual(asia.group(1).count("semaforo-neutro"), 4)

    def row(self, html, name):
        match = re.search(
            rf'<tr><th scope="row">(?:<a[^>]*>)?{re.escape(name)}(?:</a>)?'
            rf'(?:<span[^>]*>.*?</span>)?</th>.*?</tr>',
            html,
            re.S,
        )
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
                "/es/accidentes/",
                "/en/accidents/",
                "/es/responsabilidad/",
                "/en/liability/",
                "/es/comparativa/",
                "/en/comparison/",
                "/es/niveles/",
                "/en/levels/",
                "/es/preguntas/",
                "/en/faq/",
                "/es/glosario/",
                "/en/glossary/",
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
            world = re.search(r'<svg class="world-map".*?</svg>', html, re.S)
            self.assertIsNotNone(world)
            self.assertEqual(world.group(0).count("<path"), len(geometrias))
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

    def test_map_country_paths_carry_the_dataset_as_data_attributes(self):
        paises = cargar_paises(DEFAULT_MAP_PATH)
        for path, lang in (("/es/mapa/", "es"), ("/en/map/", "en")):
            html = self.client.get(path).text
            for pais in paises:
                nombre = pais.nombre_es if lang == "es" else pais.nombre_en
                tag = re.search(rf'<path[^>]*data-country="{re.escape(nombre)}"[^>]*>', html)
                self.assertIsNotNone(tag, f"{path} {nombre}")
                attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', tag.group(0)))
                self.assertEqual(unescape(attrs["data-country"]), nombre)
                self.assertEqual(attrs["data-nivel"], pais.nivel)
                self.assertEqual(attrs["data-robotaxis"], ROBOTAXI_LABEL[lang][pais.robotaxi_comercial])
                self.assertEqual(
                    unescape(attrs["data-responsable"]), RESPONSABLE_POR_NIVEL[lang][pais.nivel]
                )
                self.assertEqual(unescape(attrs["data-fuente"]), pais.fuente_oficial)
                self.assertEqual(attrs["role"], "button")
                self.assertEqual(attrs["tabindex"], "0")

    def test_map_template_has_a_single_live_card_and_keyboard_handlers(self):
        for path in ("/es/mapa/", "/en/map/"):
            html = self.client.get(path).text
            self.assertEqual(html.count('role="status"'), 1, path)
            self.assertIn('aria-live="polite"', html)
            script = re.search(r"<script>(.*?)</script>", html, re.S)
            self.assertIsNotNone(script, path)
            js = script.group(1)
            self.assertIn('addEventListener("click"', js)
            self.assertIn('addEventListener("keydown"', js)
            self.assertIn("ArrowRight", js)
            self.assertIn("prefers-reduced-motion", js)
            self.assertNotIn("<script src", html)

    def test_map_without_javascript_keeps_the_accessible_table(self):
        paises = cargar_paises(DEFAULT_MAP_PATH)
        for path in ("/es/mapa/", "/en/map/"):
            html = self.client.get(path).text
            self.assertIn('class="map-table"', html)
            self.assertIn("<caption", html)
            for column in ("data-country", "data-nivel", "data-robotaxis", "data-responsable", "data-fuente"):
                self.assertIn(column, html)
            self.assertEqual(len(re.findall(r"<tr><th scope=\"row\">", html)), len(paises), path)

    def test_modern_css_and_wcag_media_queries_are_served(self):
        css = self.client.get("/static/estilo.css")
        self.assertEqual(css.status_code, 200)
        self.assertIn("text/css", css.headers["content-type"])
        for token in ("light-dark(", "prefers-reduced-motion", "prefers-contrast: more", "@view-transition", ":focus-visible"):
            self.assertIn(token, css.text, token)
        for path in ("/es/", "/es/mapa/"):
            html = self.client.get(path).text
            self.assertIn(f'<link rel="stylesheet" href="{marco.STYLESHEET}">', html)
            self.assertNotIn("<style", html)
            self.assertNotIn("<script src", html)
            self.assertNotIn("@import", html)

    def test_end_to_end_home_publishes_the_fingerprinted_stylesheet(self):
        # Real route → published HTML → CSS request, with its cache header.
        html = self.client.get("/").text
        link = re.search(r'<link rel="stylesheet" href="(/static/estilo\.css\?v=[0-9a-f]{12})">', html)
        self.assertIsNotNone(link)
        self.assertEqual(link.group(1), marco.STYLESHEET)
        self.assertIn(">Menú<", html)
        self.assertIn("Lectura fácil", html)
        self.assertIn('<footer class="pie">', html)
        css = self.client.get(link.group(1))
        self.assertEqual(css.status_code, 200)
        self.assertIn("text/css", css.headers["content-type"])
        self.assertEqual(css.headers["cache-control"], "public, max-age=31536000, immutable")
        for family in ("barlow-400", "barlow-condensed-700"):
            self.assertRegex(css.text, rf"url\(fonts/{family}\.woff2\?v=[0-9a-f]{{12}}\)")
        self.assertIn("Estado", self.client.get("/estado").text)

    def test_map_verified_source_seal_uses_native_popover_and_official_link(self):
        html = self.client.get("/es/mapa/").text
        catalog = web.load_catalog(DEFAULT_CATALOG_PATH)
        verified_at = max(
            entry.provenance.verified_at
            for entry in catalog.entries
            if entry.payload.jurisdiction == "ES"
        )
        self.assertIn("Fuente verificada", html)
        self.assertIn('class="seal"', html)
        self.assertRegex(html, r'popovertarget="seal-map-ES"')
        popover = re.search(
            r'<div class="seal-pop" id="seal-map-ES" popover>(.*?)</div>', html, re.S
        )
        self.assertIsNotNone(popover)
        self.assertIn("DGT", popover.group(1))
        self.assertIn(web._iso_date(verified_at), popover.group(1))
        self.assertIn('href="https://www.dgt.es/', popover.group(1))

    def test_map_seal_date_is_per_country_and_sin_dato_without_entries(self):
        catalog = web.load_catalog(DEFAULT_CATALOG_PATH)

        def entry_with(entry, verified_at):
            return entry.model_copy(
                update={
                    "provenance": entry.provenance.model_copy(
                        update={"verified_at": verified_at}
                    )
                }
            )

        entries = tuple(
            entry_with(entry, "2025-03-04")
            if entry.payload.jurisdiction == "ES"
            else entry_with(entry, "2024-02-03")
            if entry.payload.jurisdiction in ("US-CA", "US-FED")
            else entry
            for entry in catalog.entries
        )
        html = web.render_map(
            cargar_paises(DEFAULT_MAP_PATH),
            geometrias=(),
            catalog=catalog.model_copy(update={"entries": entries}),
        )

        def popover(iso: str) -> str:
            match = re.search(
                rf'<div class="seal-pop" id="seal-map-{iso}" popover>(.*?)</div>', html, re.S
            )
            self.assertIsNotNone(match, iso)
            return match.group(1)

        self.assertIn("04/03/2025", popover("ES"))
        # US-CA / US-FED map to the US seal, not the global max.
        self.assertIn("03/02/2024", popover("US"))
        self.assertNotIn("04/03/2025", popover("US"))
        self.assertIn("31/12/2026", popover("DE"))
        # No catalog entries for the UAE -> no borrowed date.
        ae = popover("AE")
        self.assertIn("sin dato", ae)
        self.assertNotIn("<time", ae)

    def test_traffic_light_and_comparison_are_calculated_per_jurisdiction(self):
        catalog = web.load_catalog(DEFAULT_CATALOG_PATH)

        def with_date(entry, verified_at):
            return entry.model_copy(
                update={
                    "provenance": entry.provenance.model_copy(
                        update={"verified_at": verified_at}
                    )
                }
            )

        entries = tuple(
            with_date(entry, "2025-03-04")
            if entry.payload.jurisdiction == "ES"
            else entry
            for entry in catalog.entries
            if entry.payload.jurisdiction != "JP"
        )
        reduced = catalog.model_copy(update={"entries": entries})

        # Portada: ambos países aparecen; Japón sin entradas queda neutro y España conserva su estado.
        for lang, no_data, spain_status, spain_light, japan, spain in (
            ("es", "sin dato", "Solo en pruebas", "semaforo-amarillo", "Japón", "España"),
            ("en", "no data", "Trials only", "semaforo-amarillo", "Japan", "Spain"),
        ):
            html = web.render_home(reduced, lang)
            japan_row = re.search(
                rf'<tr><th scope="row">(?:(?!</tr>).)*?{re.escape(japan)}(?:(?!</tr>).)*?</tr>',
                html,
                re.S,
            )
            self.assertIsNotNone(japan_row, lang)
            self.assertIn("semaforo-neutro", japan_row.group(0))
            self.assertIn(no_data, japan_row.group(0))
            self.assertNotIn("semaforo-rojo", japan_row.group(0))
            spain_row = re.search(
                rf'<tr><th scope="row">(?:(?!</tr>).)*?{re.escape(spain)}(?:(?!</tr>).)*?</tr>',
                html,
                re.S,
            )
            self.assertIsNotNone(spain_row, lang)
            self.assertIn(spain_light, spain_row.group(0))
            self.assertIn(spain_status, spain_row.group(0))

        # Semáforo del mapa: Japón neutro sin fecha prestada; España muestra solo su propia fecha.
        map_html = web.render_map(
            cargar_paises(DEFAULT_MAP_PATH), lang="es", geometrias=(), catalog=reduced, easy_read=True
        )
        japan_map_row = re.search(
            r'<tr><th scope="row">(?:(?!</tr>).)*?Japón.*?</tr>', map_html, re.S
        )
        self.assertIsNotNone(japan_map_row)
        self.assertIn("semaforo-neutro", japan_map_row.group(0))
        self.assertIn("sin dato", japan_map_row.group(0))
        spain_seal = re.search(
            r'<div class="seal-pop" id="seal-map-ES" popover>(.*?)</div>', map_html, re.S
        )
        self.assertIsNotNone(spain_seal)
        self.assertIn("04/03/2025", spain_seal.group(1))

    def test_map_easy_read_renders_short_text_and_traffic_light(self):
        response = self.client.get("/es/mapa/?lectura-facil=1")
        self.assertEqual(response.status_code, 200)
        html = response.text
        self.assertIn("Semáforo", html)
        self.assertIn("Conduce solo en zonas concretas (nivel 4)", html)
        self.assertIn("No hay robotaxi", html)
        self.assertNotIn("SAE", html)
        self.assertIn("Lectura fácil", self.client.get("/es/mapa/").text)

        def fila(nombre: str) -> str:
            match = re.search(
                rf'<tr><th scope="row">(?:(?!</tr>).)*?{re.escape(nombre)}</th>.*?</tr>',
                html,
                re.S,
            )
            self.assertIsNotNone(match, nombre)
            return match.group(0)

        # Traffic light follows the legal status, not commercial robotaxi presence:
        # Germany is in force without robotaxis (green), Spain is trials only (amber),
        # the UK has a law but no authorisation (red).
        self.assertIn("semaforo-verde", fila("Alemania"))
        self.assertIn("semaforo-amarillo", fila("España"))
        self.assertIn("semaforo-rojo", fila("Reino Unido"))
        # A country with no catalog entries is unknown, not a red "not allowed".
        emiratos = fila("Emiratos Árabes Unidos")
        self.assertIn("semaforo-neutro", emiratos)
        self.assertIn("sin dato", emiratos)
        self.assertNotIn("semaforo-rojo", emiratos)

    def test_map_search_filters_ssr_table_and_countries(self):
        html = self.client.get("/es/mapa/?q=estados+unidos").text
        self.assertIn("Estados Unidos", html)
        row = re.search(r'<tr><th scope="row">Estados Unidos</th>(.*?)</tr>', html, re.S)
        self.assertIsNotNone(row)
        self.assertEqual(len(re.findall(r'<tr><th scope="row">', html)), 1)
        self.assertNotIn("Alemania", html)
        self.assertNotIn("España", html)
        self.assertIn('method="get"', html)
        self.assertIn('name="q"', html)
        self.assertIn("¿Es legal en mi país?", self.client.get("/es/mapa/").text)
        form = re.search(r'<form class="search".*?</form>', html, re.S)
        self.assertIsNotNone(form)
        self.assertIn('action="/es/mapa/"', form.group(0))

    def test_home_search_and_link_to_map_end_to_end(self):
        home = self.client.get("/es/").text
        self.assertIn('href="/es/mapa/"', home)
        self.assertIn("¿Es legal en mi país?", home)
        form = re.search(r'<form class="search".*?</form>', home, re.S)
        self.assertIsNotNone(form)
        self.assertIn('action="/es/"', form.group(0))
        filtered = self.client.get("/es/?q=alemania").text
        self.assertIn("Alemania", filtered)
        self.assertIn('id="de-afgbv"', filtered)
        self.assertNotIn("España", filtered)
        map_html = self.client.get("/es/mapa/?q=alemania").text
        self.assertIn("Alemania", map_html)
        self.assertNotIn("Estados Unidos", map_html)

    def test_country_page_renders_name_region_level_liability_and_sources(self):
        es = self.client.get("/es/europa/espana/")
        self.assertEqual(es.status_code, 200)
        self.assertIn('lang="es"', es.text)
        self.assertIn("<h1>España</h1>", es.text)
        self.assertIn("<dt>Región</dt><dd>Europa</dd>", es.text)
        self.assertIn("<dt>Nivel SAE vigente</dt><dd>L4</dd>", es.text)
        self.assertIn("<dt>Responsable legal</dt><dd>Operador autorizado</dd>", es.text)
        self.assertIn('href="/es/"', es.text)
        self.assertIn(f'hreflang="en" href="{web.BASE_URL}/en/europe/spain/"', es.text)
        entries = [
            entry
            for entry in web.load_catalog(DEFAULT_CATALOG_PATH).entries
            if entry.payload.jurisdiction == "ES"
        ]
        for entry in entries:
            self.assertIn(entry.provenance.source_url, es.text)
            self.assertIn(entry.payload.instrument, es.text)

        en = self.client.get("/en/europe/spain/")
        self.assertEqual(en.status_code, 200)
        self.assertIn("<h1>Spain</h1>", en.text)
        self.assertIn("<dt>Region</dt><dd>Europe</dd>", en.text)
        self.assertIn("<dt>SAE level in force</dt><dd>L4</dd>", en.text)
        self.assertIn("<dt>Responsible party</dt><dd>Authorised operator</dd>", en.text)
        self.assertIn('href="/en/"', en.text)
        for entry in entries:
            self.assertIn(entry.provenance.source_url, en.text)

    def test_country_pages_exist_for_every_catalog_country_and_unknown_is_404(self):
        for iso, spec in web.COUNTRY_FICHAS.items():
            for lang in ("es", "en"):
                response = self.client.get(web.country_paths(iso)[lang])
                self.assertEqual(response.status_code, 200, f"{iso} {lang}")
                self.assertIn(spec[f"name_{lang}"], response.text)
        self.assertEqual(self.client.get("/es/europa/atlantida/").status_code, 404)
        self.assertEqual(self.client.get("/en/asia/narnia/").status_code, 404)

    def test_home_search_block_and_country_table_share_grid_container(self):
        for path in ("/es/", "/en/"):
            html = self.client.get(path).text
            grid = re.search(r'<div class="countries-grid">(.*?)</div>\n<h2>', html, re.S)
            self.assertIsNotNone(grid, path)
            self.assertIn('<form class="search"', grid.group(1))
            self.assertIn('<table class="answers">', grid.group(1))
        css = self.client.get("/static/estilo.css").text
        self.assertIn(
            ".countries-grid { display: grid; grid-template-columns: minmax(0, 1fr)", css
        )

    def test_home_links_to_map_calendar_and_comparator_in_both_languages(self):
        for path, links in (
            ("/es/", ("/es/mapa/", "/es/2027/", "/es/comparador/")),
            ("/en/", ("/en/map/", "/en/2027/", "/en/comparator/")),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            for link in links:
                self.assertIn(f'href="{link}"', response.text)


    def test_new_views_linked_from_home_render_expected_blocks_end_to_end(self):
        home = self.client.get("/es/").text
        hrefs = set(re.findall(r'href="([^"]+)"', home))
        catalog = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
        country_entry = next(
            entry for entry in catalog["entries"]
            if entry["payload"]["jurisdiction"] == "DE"
        )
        country_href = web.country_paths("DE")["es"]
        new_views = {
            "levels": "/es/niveles/",
            "accidents": "/es/accidentes/",
            "faq": "/es/preguntas/",
            "glossary": "/es/glosario/",
            "country": country_href,
        }
        for view, href in new_views.items():
            self.assertIn(href, hrefs, view)

        levels = self.client.get(new_views["levels"])
        self.assertEqual(levels.status_code, 200)
        self.assertIn('<ol class="sae-ladder">', levels.text)
        self.assertEqual(levels.text.count('class="sae-step"'), 6)
        self.assertIn("Nivel 5", levels.text)

        accidents = self.client.get(new_views["accidents"])
        self.assertEqual(accidents.status_code, 200)
        self.assertIn('<svg class="accidents-chart"', accidents.text)
        self.assertIn("<caption class=\"sr-only\">", accidents.text)

        comparison = self.client.get("/es/comparativa/")
        self.assertEqual(comparison.status_code, 200)
        self.assertIn("<table>", comparison.text)
        self.assertIn(">España</a></th>", comparison.text)
        self.assertIn("Nivel SAE", comparison.text)

        faq = self.client.get(new_views["faq"])
        self.assertEqual(faq.status_code, 200)
        self.assertIn('class="faq"', faq.text)
        self.assertIn("¿Son seguros los coches autónomos?", faq.text)
        self.assertIn('href="/es/accidentes/"', faq.text)

        glossary = self.client.get(new_views["glossary"])
        self.assertEqual(glossary.status_code, 200)
        self.assertIn('<dl class="glossary">', glossary.text)
        self.assertLess(glossary.text.index("<dt>ADAS</dt>"), glossary.text.index("<dt>SAE</dt>"))
        self.assertIn("<dt>ODD</dt>", glossary.text)

        country = self.client.get(new_views["country"])
        self.assertEqual(country.status_code, 200)
        self.assertIn("Alemania", country.text)
        self.assertIn(country_entry["provenance"]["source_url"], country.text)
        self.assertIn(country_entry["payload"]["instrument"], country.text)

    def test_content_pages_use_shared_frame_and_keep_data(self):
        pages = {
            "/es/": "¿Puede conducir solo un coche hoy en mi país?",
            "/en/": "Can a car drive itself in my country today?",
            "/es/mapa/": "Mapa del robotaxi y de la conducción autónoma por país",
            "/en/map/": "Robotaxi and self-driving map by country",
            "/es/niveles/": "Nivel 5",
            "/en/levels/": "Level 5",
            "/es/accidentes/": "Incidentes mensuales",
            "/en/accidents/": "Monthly crashes",
            "/es/responsabilidad/": "Alemania",
            "/en/liability/": "Germany",
            "/es/2027/": "Entra en vigor la norma china GB 44721-2026",
            "/en/2027/": "The Chinese standard GB 44721-2026 on autonomous driving comes into force.",
            "/es/comparador/": "El conductor humano supervisa el sistema en todo momento",
            "/en/comparator/": "A human driver monitors the system at all times",
            "/es/comparativa/": "Nivel SAE",
            "/en/comparison/": "SAE level",
            "/es/preguntas/": "¿Son seguros los coches autónomos?",
            "/en/faq/": "Frequently asked questions",
            "/es/glosario/": "ADAS",
            "/en/glossary/": "ADAS",
            "/es/europa/espana/": "España",
            "/en/europe/spain/": "Spain",
        }
        for path, content in pages.items():
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            html = response.text
            self.assertIn(content, html, path)
            self.assertIn('<header class="cab">', html, path)
            self.assertIn('<nav class="menu"', html, path)
            self.assertIn('<details class="movil"><summary>', html, path)
            self.assertIn('<main class="ancho">', html, path)
            self.assertIn('<footer class="pie">', html, path)
            self.assertIn(f'<link rel="stylesheet" href="{marco.STYLESHEET}">', html, path)
            self.assertNotIn("<style", html, path)
            self.assertNotIn("<script src", html, path)
        self.assertIn('<a href="/es/mapa/" aria-current="page">', self.client.get("/es/mapa/").text)

    def test_migrated_pages_have_no_horizontal_scroll_at_all_widths(self):
        from playwright.sync_api import sync_playwright

        paths = (
            "/es/",
            "/es/comparativa/",
            "/es/mapa/",
            "/es/2027/",
            "/es/comparador/",
            "/es/accidentes/",
            "/es/niveles/",
            "/es/responsabilidad/",
            "/es/preguntas/",
            "/es/glosario/",
            "/es/europa/espana/",
            "/es/estado/",
        )
        pages = {path: with_css(self.client.get(path).text) for path in paths}
        pw = sync_playwright().start()
        try:
            browser = pw.chromium.launch()
        except Exception:
            pw.stop()
            raise
        try:
            for width in (390, 768, 1440):
                for scheme in ("light", "dark"):
                    page = browser.new_page(
                        viewport={"width": width, "height": 844}, color_scheme=scheme
                    )
                    for path, html in pages.items():
                        page.set_content(html)
                        scroll_width = page.evaluate("document.documentElement.scrollWidth")
                        inner_width = page.evaluate("window.innerWidth")
                        self.assertLessEqual(
                            scroll_width, inner_width, f"{path} {width}px {scheme}"
                        )
                    page.close()
        finally:
            browser.close()
            pw.stop()

    def test_navigation_links_exist_in_english_with_equivalent_texts(self):
        en = self.client.get("/en/").text
        nav = re.search(r'<nav class="menu"[^>]*>(.*?)</nav>', en, re.S)
        self.assertIsNotNone(nav)
        expected_nav = {
            "/en/map/": "Countries",
            "/en/levels/": "Levels",
            "/en/accidents/": "Accidents",
            "/en/liability/": "Liability",
            "/en/2027/": "Calendar",
            "/en/comparator/": "Car, robotaxi or bus",
            "/en/faq/": "Frequently asked questions",
            "/en/glossary/": "Glossary",
        }
        for href, label in expected_nav.items():
            self.assertIn(f'<a href="{href}">{label}</a>', nav.group(1), href)
        self.assertIn('href="/en/europe/spain/"', en)
        es = self.client.get("/es/").text
        es_nav = re.search(r'<nav class="menu"[^>]*>(.*?)</nav>', es, re.S)
        self.assertIsNotNone(es_nav)
        expected_es_nav = {
            "/es/mapa/": "Países",
            "/es/niveles/": "Niveles",
            "/es/accidentes/": "Accidentes",
            "/es/responsabilidad/": "Quién responde",
            "/es/2027/": "Calendario",
            "/es/comparador/": "Coche, robotaxi o bus",
            "/es/preguntas/": "Preguntas frecuentes",
            "/es/glosario/": "Glosario",
        }
        for href, label in expected_es_nav.items():
            self.assertIn(f'<a href="{href}">{label}</a>', es_nav.group(1), href)
        self.assertIn('href="/es/europa/espana/"', es)
        for path in ("/en/faq/", "/en/glossary/", "/es/preguntas/", "/es/glosario/"):
            self.assertEqual(self.client.get(path).status_code, 200, path)

class HomeLayoutTest(unittest.TestCase):
    def test_home_has_no_horizontal_scroll_at_390(self):
        from playwright.sync_api import sync_playwright

        html = web.render_home(
            web.load_catalog(DEFAULT_CATALOG_PATH),
            "es",
            monthly=monthly_fixture(3),
        )
        pw = sync_playwright().start()
        try:
            browser = pw.chromium.launch()
        except Exception:
            pw.stop()
            raise
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_content(with_css(html))
            scroll_width = page.evaluate("document.documentElement.scrollWidth")
            inner_width = page.evaluate("window.innerWidth")
            self.assertLessEqual(scroll_width, inner_width)
        finally:
            browser.close()
            pw.stop()


class CalendarAndComparadorLayoutTest(unittest.TestCase):
    def test_four_pages_have_no_horizontal_scroll_at_390(self):
        from playwright.sync_api import sync_playwright

        hitos = cargar_calendario(DEFAULT_CALENDAR_PATH)
        comparador = cargar_comparador(DEFAULT_COMPARADOR_PATH)
        pages = {
            "es calendar": web.render_calendar(hitos, "es"),
            "en calendar": web.render_calendar(hitos, "en"),
            "es comparador": web.render_comparador(comparador, "es"),
            "en comparador": web.render_comparador(comparador, "en"),
        }
        pw = sync_playwright().start()
        try:
            browser = pw.chromium.launch()
        except Exception:
            pw.stop()
            raise
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            for name, html in pages.items():
                page.set_content(with_css(html))
                scroll_width = page.evaluate("document.documentElement.scrollWidth")
                inner_width = page.evaluate("window.innerWidth")
                self.assertLessEqual(scroll_width, inner_width, name)
                # Each cell shows its column name as a block on mobile.
                self.assertEqual(page.locator(".cell-label").first.is_visible(), True, name)
                self.assertEqual(page.locator(".cell-label").count() >= 15, True, name)
        finally:
            browser.close()
            pw.stop()


class MapCardInteractionTest(unittest.TestCase):
    def test_country_card_fills_with_mouse_and_keyboard(self):
        from playwright.sync_api import sync_playwright

        html = web.render_map(cargar_paises(DEFAULT_MAP_PATH), "es")
        pw = sync_playwright().start()
        try:
            browser = pw.chromium.launch()
        except Exception:
            pw.stop()
            raise
        try:
            page = browser.new_page()
            page.set_content(with_css(html))
            # Mouse: activating a country fills the single live card.
            page.eval_on_selector(
                'path[data-country="España"]',
                "el => el.dispatchEvent(new MouseEvent('click', {bubbles: true}))",
            )
            card = page.inner_text("#map-card")
            self.assertIn("España", card)
            self.assertIn("L2+", card)
            self.assertIn("Conductor humano", card)
            self.assertIn("dgt.es", card)
            # Keyboard: Enter/Space fill the card, arrows move between countries.
            page.focus('path[data-country="España"]')
            page.keyboard.press("Enter")
            self.assertIn("España", page.inner_text("#map-card"))
            page.keyboard.press("Space")
            self.assertIn("España", page.inner_text("#map-card"))
            page.keyboard.press("ArrowRight")
            activo = page.evaluate("document.activeElement.getAttribute('data-country')")
            self.assertTrue(activo, "arrow keys must move the focus between countries")
            self.assertNotEqual(activo, "España")
            page.keyboard.press("Enter")
            self.assertIn(activo, page.inner_text("#map-card"))
            # The card stays a single status region that announces the country.
            self.assertEqual(page.locator('[role="status"]').count(), 1)
            self.assertEqual(page.get_attribute("#map-card", "aria-live"), "polite")
        finally:
            browser.close()
            pw.stop()


class AccidentsAndLiabilityTest(unittest.TestCase):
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

    def test_accidents_page_has_svg_chart_accessible_table_and_assisted_driving_figure(self):
        for path, figure, caption in (
            (
                "/es/accidentes/",
                r"<strong>\d+</strong> [^<]*conducción asistida \(ADAS\)",
                "Incidentes mensuales",
            ),
            (
                "/en/accidents/",
                r"<strong>\d+</strong> [^<]*assisted driving \(ADAS\)",
                "Monthly crashes",
            ),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            html = response.text
            self.assertRegex(html, r'<svg class="accidents-chart"[^>]*role="img"')
            self.assertIn("aria-label=", html)
            self.assertIn('<caption class="sr-only">', html)
            self.assertIn(caption, html)
            self.assertRegex(html, figure)
            self.assertNotIn("autónoma (ADAS)", html)
            self.assertNotIn("autonomous driving (ADAS)", html)
            self.assertIn(main.collector.NHTSA_SGO_URLS[0], html)

    def test_sae_levels_page_shows_all_six_levels_in_both_languages(self):
        for path, prefix in (("/es/niveles/", "Nivel"), ("/en/levels/", "Level")):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            html = response.text
            self.assertIn('<ol class="sae-ladder">', html)
            self.assertEqual(html.count('class="sae-step"'), 6, path)
            for number in range(6):
                self.assertIn(f"{prefix} {number}", html, path)
                self.assertIn(f'id="nivel-{number}"', html, path)
            self.assertIn("Ejemplo:" if prefix == "Nivel" else "Example:", html)

    def test_comparison_filters_by_region_and_sae_with_get_form(self):
        def country_cell(country):
            return f'>{country}</a></th>'

        all_html = self.client.get("/es/comparativa/").text
        self.assertEqual(all_html.count('<th scope="row">'), 9)
        for country in ("España", "Alemania", "China", "Estados Unidos"):
            self.assertIn(country_cell(country), all_html)

        europe = self.client.get("/es/comparativa/?region=EU").text
        self.assertIn('<option value="EU" selected>', europe)
        for country in ("España", "Alemania", "Reino Unido", "Francia"):
            self.assertIn(country_cell(country), europe)
        for country in ("China", "Japón", "Corea del Sur", "Singapur", "Estados Unidos"):
            self.assertNotIn(country_cell(country), europe)

        level3 = self.client.get("/es/comparativa/?sae=3").text
        self.assertIn('<option value="3" selected>', level3)
        for country in ("España", "Reino Unido", "Francia", "China", "Estados Unidos"):
            self.assertIn(country_cell(country), level3)
        for country in ("Alemania", "Japón", "Corea del Sur", "Singapur"):
            self.assertNotIn(country_cell(country), level3)

        english = self.client.get("/en/comparison/?region=ASIA&sae=4").text
        self.assertIn('<option value="ASIA" selected>', english)
        self.assertIn('<option value="4" selected>', english)
        for country in ("China", "Japan", "South Korea", "Singapore"):
            self.assertIn(country_cell(country), english)
        self.assertNotIn(country_cell("Spain"), english)

    def test_liability_page_returns_200_with_catalog_country_block(self):
        catalog = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
        self.assertTrue(any(e["payload"]["jurisdiction"] == "DE" for e in catalog["entries"]))
        for path, country, party in (
            ("/es/responsabilidad/", "Alemania", "Operador autorizado"),
            ("/en/liability/", "Germany", "Authorised operator"),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertIn('<caption class="sr-only">', response.text)
            row = re.search(
                rf'<tr><th scope="row">(?:<a[^>]*>)?{re.escape(country)}(?:</a>)?</th>.*?</tr>',
                response.text,
                re.S,
            )
            self.assertIsNotNone(row, path)
            self.assertIn(party, row.group(0))
            self.assertIn("https://", row.group(0))


def _ui_texts(table):
    """Every UI string of a translation table, flattened."""
    out: list[str] = []
    if isinstance(table, str):
        out.append(table)
    elif isinstance(table, dict):
        for value in table.values():
            out.extend(_ui_texts(value))
    elif isinstance(table, (list, tuple)):
        for value in table:
            out.extend(_ui_texts(value))
    return out


def _only_in(lang: str, other: str) -> set[str]:
    """UI strings of `lang` that no page in `other` may show."""
    from app import marco, status

    tables = (web.TEXT, marco.TEXT, status.TEXT, status.STATE_LABELS, status.OVERALL_LABELS)
    mine = {text for table in tables for text in _ui_texts(table[lang])}
    theirs = {text for table in tables for text in _ui_texts(table[other])}
    mine |= {text for labels in status.AUTHORITY_LABELS[lang].values() for text in [labels]}
    return {
        text.strip()
        for text in mine - theirs
        if len(text.strip()) > 3 and re.search(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]", text)
    }


def _visible(html: str) -> str:
    html = re.sub(r"<script.*?</script>", " ", html, flags=re.S)
    html = re.sub(r"<style.*?</style>", " ", html, flags=re.S)
    html = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", unescape(html))


class MigratedPagesTest(unittest.TestCase):
    """Estado, Compartir and the error pages: shared frame and no mixed languages."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = str(Path(tmp.name) / "migrated.sqlite")
        self.conn = storage.connect(db_path)
        self.addCleanup(self.conn.close)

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
        reports = json.loads((ROOT / "tests" / "fixtures" / "share_month.json").read_text())["reports"]
        fields = list(dict.fromkeys(key for report in reports for key in report))
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=fields)
        writer.writeheader()
        writer.writerows(reports)
        body = buffer.getvalue().encode("utf-8")
        transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))
        with httpx.Client(transport=transport) as client:
            main.update_accidents(self.conn, client=client, urls=main.collector.NHTSA_SGO_URLS)

    def test_estado_compartir_and_error_pages_carry_the_frame_in_both_languages(self):
        pages = {
            "/es/estado/": ("es", '<a href="/es/estado/" aria-current="page">'),
            "/en/estado/": ("en", '<a href="/en/estado/" aria-current="page">'),
            "/estado": ("es", None),
            "/compartir/": ("es", None),
        }
        for path, (lang, current) in pages.items():
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            html = response.text
            self.assertIn(f'<html lang="{lang}">', html, path)
            self.assertIn('<header class="cab">', html, path)
            self.assertIn('<nav class="menu"', html, path)
            self.assertIn('<details class="movil"><summary>', html, path)
            self.assertIn('<footer class="pie">', html, path)
            self.assertIn(f'<link rel="stylesheet" href="{marco.STYLESHEET}">', html, path)
            self.assertNotIn("<style", html, path)
            if current:
                self.assertIn(current, html, path)

    def test_error_pages_carry_the_frame_in_both_languages(self):
        for path, lang, heading in (
            ("/es/no-existe/", "es", "Página no encontrada"),
            ("/en/does-not-exist/", "en", "Page not found"),
            ("/es/europa/atlantida/", "es", "Página no encontrada"),
            ("/en/asia/narnia/", "en", "Page not found"),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 404, path)
            html = response.text
            self.assertIn(f'<html lang="{lang}">', html, path)
            self.assertIn(f"<h1>{heading}</h1>", html, path)
            self.assertIn('<header class="cab">', html, path)
            self.assertIn('<nav class="menu"', html, path)
            self.assertIn('<footer class="pie">', html, path)
            self.assertIn(f'<link rel="stylesheet" href="{marco.STYLESHEET}">', html, path)

    def test_method_and_server_errors_use_the_same_frame(self):
        response = self.client.post("/es/")
        self.assertEqual(response.status_code, 405)
        self.assertIn('<header class="cab">', response.text)
        self.assertIn('<footer class="pie">', response.text)
        request = Request(
            {
                "type": "http",
                "scheme": "http",
                "server": ("testserver", 80),
                "path": "/en/estado/",
                "method": "GET",
                "headers": [],
                "query_string": b"",
            }
        )
        page = asyncio.run(main.server_error(request, RuntimeError("boom")))
        self.assertEqual(page.status_code, 500)
        body = page.body.decode("utf-8")
        self.assertIn('<html lang="en">', body)
        self.assertIn("The page could not be loaded", body)
        self.assertIn('<footer class="pie">', body)

    def test_json_endpoints_keep_answering_json_errors(self):
        response = self.client.get("/compartir.json")
        self.assertEqual(response.status_code, 200)
        response = self.client.get("/api/v1/nope.json")
        self.assertEqual(response.status_code, 404)
        self.assertIn("application/json", response.headers["content-type"])

    def test_migrated_pages_have_no_text_from_the_other_language(self):
        en_words = _only_in("en", "es")
        es_words = _only_in("es", "en")
        for path, other, words in (
            ("/es/estado/", "en", en_words),
            ("/estado", "en", en_words),
            ("/compartir/", "en", en_words),
            ("/es/no-existe/", "en", en_words),
            ("/en/estado/", "es", es_words),
            ("/en/does-not-exist/", "es", es_words),
        ):
            text = _visible(self.client.get(path).text)
            leaked = [
                word for word in words
                if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text)
            ]
            self.assertEqual(leaked, [], path)


if __name__ == "__main__":
    unittest.main()
