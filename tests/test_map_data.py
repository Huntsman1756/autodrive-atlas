import csv
import io
import json
import re
import tempfile
import unittest
from html import unescape
from pathlib import Path

from fastapi.testclient import TestClient

from app import main, storage
from app.map_data import (
    CAMPOS,
    DEFAULT_MAP_PATH,
    DEFAULT_WORLD_ATLAS_PATH,
    ISO_ALPHA2,
    SVG_ALTO,
    SVG_ANCHO,
    PaisMapa,
    cargar_paises,
    cargar_topojson,
    topojson_a_svg,
)

ROOT = Path(__file__).resolve().parent.parent


class MapDatasetTest(unittest.TestCase):
    def test_real_dataset_is_valid_and_covers_studied_countries(self):
        paises = cargar_paises(DEFAULT_MAP_PATH)
        isos = {pais.iso for pais in paises}
        for iso in ("CN", "GB", "US", "JP", "DE", "ES", "FR", "AE"):
            self.assertIn(iso, isos)
        for pais in paises:
            self.assertIn(pais.iso, ISO_ALPHA2)
            self.assertEqual(len(pais.iso), 2)
            self.assertTrue(pais.fuente_oficial.startswith("https://"))
            self.assertIn(pais.nivel, ("L2+", "L3", "L4"))
            self.assertIsInstance(pais.robotaxi_comercial, bool)

    def test_vendored_world_atlas_topojson_is_valid_and_covers_dataset_countries(self):
        geometrias = cargar_topojson(DEFAULT_WORLD_ATLAS_PATH)
        self.assertTrue(geometrias)
        ids = {str(geometria.get("id")) for geometria in geometrias}
        for numerico in ("156", "840", "826", "392", "276", "724", "250", "784"):
            self.assertIn(numerico, ids)
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps({"hola": "mundo"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                cargar_topojson(bad)
            not_object = Path(tmp) / "lista.json"
            not_object.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                cargar_topojson(not_object)

    def test_invalid_iso_rejected(self):
        with self.assertRaises(ValueError):
            PaisMapa.model_validate(
                {
                    "iso": "XX",
                    "nombre_es": "Inventado",
                    "nombre_en": "Invented",
                    "nivel": "L3",
                    "robotaxi_comercial": False,
                    "fuente_oficial": "https://example.gob/",
                }
            )

    def test_invalid_url_rejected(self):
        for url in ("http://example.gob/", "ftp://example.gob/", "no-es-url"):
            with self.assertRaises(ValueError):
                PaisMapa.model_validate(
                    {
                        "iso": "ES",
                        "nombre_es": "España",
                        "nombre_en": "Spain",
                        "nivel": "L2+",
                        "robotaxi_comercial": False,
                        "fuente_oficial": url,
                    }
                )

    def test_invalid_level_rejected(self):
        with self.assertRaises(ValueError):
            PaisMapa.model_validate(
                {
                    "iso": "ES",
                    "nombre_es": "España",
                    "nombre_en": "Spain",
                    "nivel": "L9",
                    "robotaxi_comercial": False,
                    "fuente_oficial": "https://www.dgt.es/",
                }
            )

    def test_missing_required_country_rejected(self):
        raw = json.loads(DEFAULT_MAP_PATH.read_text(encoding="utf-8"))
        partial = [item for item in raw if item["iso"] != "AE"]
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        self.addCleanup(Path(tmp.name).unlink)
        json.dump(partial, tmp)
        tmp.close()
        with self.assertRaises(ValueError):
            cargar_paises(tmp.name)


class MapSvgTest(unittest.TestCase):
    def test_real_topojson_decodes_to_svg_paths_and_country_names(self):
        topo = json.loads(DEFAULT_WORLD_ATLAS_PATH.read_text(encoding="utf-8"))
        geometrias = topojson_a_svg(topo)
        self.assertEqual(len(geometrias), len(topo["objects"]["countries"]["geometries"]))
        by_id = {geom.id: geom for geom in geometrias if geom.id}
        for numerico, nombre in (
            ("156", "China"),
            ("840", "United States of America"),
            ("724", "Spain"),
            ("392", "Japan"),
        ):
            geom = by_id[numerico]
            self.assertEqual(geom.nombre, nombre)
            self.assertTrue(geom.path.startswith("M"), nombre)
            self.assertTrue(geom.path.endswith("Z"), nombre)
            self.assertIn("L", geom.path)
        self.assertTrue(all(geom.path and geom.nombre for geom in geometrias))
        with self.assertRaises(ValueError):
            topojson_a_svg({"hola": "mundo"})

    def test_antimeridian_rings_are_split_without_rays_across_the_map(self):
        topo = json.loads(DEFAULT_WORLD_ATLAS_PATH.read_text(encoding="utf-8"))
        geometrias = topojson_a_svg(topo)
        by_id = {geom.id: geom for geom in geometrias if geom.id}
        # Russia, Fiji and Antarctica cross the antimeridian: each ring becomes several subpaths.
        for numerico in ("643", "242", "010"):
            self.assertGreater(by_id[numerico].path.count("M"), 2, numerico)
        for geom in geometrias:
            for subcamino in geom.path.split("M")[1:]:
                coords = re.findall(r"(-?[\d.]+),(-?[\d.]+)", subcamino)
                xs = [float(x) for x, _ in coords]
                for x1, x2 in zip(xs, xs[1:]):
                    self.assertLessEqual(abs(x2 - x1), SVG_ANCHO / 2, geom.nombre)
                # Closing edge: only Antarctica's bottom border may span more than half the map.
                if abs(xs[-1] - xs[0]) > SVG_ANCHO / 2:
                    self.assertEqual(geom.nombre, "Antarctica")
                    self.assertGreater(float(coords[0][1]), SVG_ALTO / 2)

    def test_alaska_stays_whole(self):
        topo = json.loads(DEFAULT_WORLD_ATLAS_PATH.read_text(encoding="utf-8"))
        usa = next(geom for geom in topojson_a_svg(topo) if geom.id == "840")
        subcaminos = usa.path.split("M")[1:]
        self.assertEqual(len(subcaminos), 10)
        alaska = [
            [float(x) for x, _ in re.findall(r"(-?[\d.]+),(-?[\d.]+)", sub)]
            for sub in subcaminos
        ]
        self.assertTrue(any(min(xs) < 30 and max(xs) > 90 for xs in alaska), "Alaska partida")


class MapEndpointsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = str(Path(tmp.name) / "map.sqlite")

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

    def test_json_endpoint_matches_dataset(self):
        response = self.client.get("/data/paises.json")
        self.assertEqual(response.status_code, 200)
        rows = response.json()
        paises = cargar_paises(DEFAULT_MAP_PATH)
        self.assertEqual(len(rows), len(paises))
        for row in rows:
            self.assertEqual(set(row), set(CAMPOS))

    def test_every_svg_country_in_the_dataset_has_all_card_attributes(self):
        """No interactive country can reach the card without its five data-* fields."""
        paises = cargar_paises(DEFAULT_MAP_PATH)
        html = self.client.get("/es/mapa/").text
        campos = (
            "data-country",
            "data-nivel",
            "data-robotaxis",
            "data-responsable",
            "data-fuente",
        )
        etiquetas = re.findall(r"<path[^>]*>", html)
        interactivas = [etiqueta for etiqueta in etiquetas if "data-country=" in etiqueta]
        self.assertEqual(len(interactivas), len(paises))
        nombres = set()
        for etiqueta in interactivas:
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', etiqueta))
            for campo in campos:
                self.assertIn(campo, attrs, etiqueta[:160])
                self.assertTrue(unescape(attrs[campo]), f"{campo} empty: {etiqueta[:160]}")
            self.assertIn(attrs["data-nivel"], ("L2+", "L3", "L4"))
            self.assertTrue(attrs["data-fuente"].startswith("https://"))
            nombres.add(unescape(attrs["data-country"]))
        # Every country of the dataset has its own SVG path, with all attributes on it.
        self.assertEqual(nombres, {pais.nombre_es for pais in paises})

    def test_csv_endpoint_has_header_and_same_rows_and_fields_as_json(self):
        json_rows = self.client.get("/data/paises.json").json()
        response = self.client.get("/data/paises.csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.headers["content-type"])
        parsed = list(csv.reader(io.StringIO(response.text)))
        header, rows = parsed[0], parsed[1:]
        self.assertEqual(header, list(CAMPOS))
        self.assertEqual(len(rows), len(json_rows))
        for row, json_row in zip(rows, json_rows):
            self.assertEqual(len(row), len(header))
            self.assertEqual(dict(zip(header, row))["iso"], json_row["iso"])
            self.assertEqual(dict(zip(header, row))["nivel"], json_row["nivel"])
            self.assertEqual(dict(zip(header, row))["fuente_oficial"], json_row["fuente_oficial"])
            self.assertEqual(dict(zip(header, row))["robotaxi_comercial"], str(json_row["robotaxi_comercial"]).lower())


if __name__ == "__main__":
    unittest.main()
