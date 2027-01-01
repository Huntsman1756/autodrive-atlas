import re
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import main, storage
from app.comparador import DEFAULT_COMPARADOR_PATH, cargar_comparador

TABLE_RE = re.compile(r"<table>(.*?)</table>", re.S)
HEADER_RE = re.compile(r'<th scope="col">(.*?)</th>')
ROW_RE = re.compile(r"<tr>(.*?)</tr>", re.S)
CELL_RE = re.compile(r"<td>(.*?)</td>", re.S)


class ComparadorDatasetTest(unittest.TestCase):
    def test_dataset_has_three_columns_and_required_rows_with_sources(self):
        comparador = cargar_comparador(DEFAULT_COMPARADOR_PATH)
        self.assertEqual(
            [columna.id for columna in comparador.columnas],
            ["particular", "robotaxi", "transporte_publico"],
        )
        row_ids = [fila.id for fila in comparador.filas]
        for expected in (
            "quien_conduce",
            "nivel_sae",
            "disponibilidad_geografica",
            "coste_aproximado",
            "supervisor_humano",
            "ejemplo_real",
        ):
            self.assertIn(expected, row_ids)
        for fila in comparador.filas:
            self.assertTrue(fila.fuente.startswith("https://"))
            self.assertTrue(fila.catalogo_id)
            for columna in comparador.columnas:
                self.assertTrue(getattr(fila, columna.id).es)
                self.assertTrue(getattr(fila, columna.id).en)

    def test_sae_level_row_restricts_l4_to_authorised_fleets(self):
        fila = next(f for f in cargar_comparador(DEFAULT_COMPARADOR_PATH).filas if f.id == "nivel_sae")
        self.assertIn("L2+", fila.particular.es)
        self.assertIn("L3", fila.particular.es)
        self.assertIn("No hay L4", fila.particular.es)
        self.assertIn("No L4", fila.particular.en)
        self.assertIn("L4", fila.robotaxi.es)
        self.assertIn("flotas autorizadas", fila.robotaxi.es)
        self.assertIn("L4", fila.robotaxi.en)
        self.assertIn("authorised fleets", fila.robotaxi.en)


class ComparadorRoutesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = str(Path(tmp.name) / "comparador.sqlite")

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

    def _assert_page(self, path, lang, headers, labels):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn(f'lang="{lang}"', response.text)
        table = TABLE_RE.search(response.text)
        self.assertIsNotNone(table)
        column_headers = HEADER_RE.findall(table.group(1))
        self.assertEqual([h for h in column_headers], headers)
        self.assertEqual(len(column_headers), 3)
        body_rows = [row for row in ROW_RE.findall(table.group(1)) if "<th scope=\"row\">" in row]
        self.assertGreaterEqual(len(body_rows), 6)
        for label in labels:
            self.assertIn(label, response.text)
        for row in body_rows:
            self.assertEqual(len(CELL_RE.findall(row)), 3)
            self.assertIn('href="https://', row)
        return response

    def test_spanish_comparador_route(self):
        response = self._assert_page(
            "/es/comparador/",
            "es",
            ["Coche particular", "Robotaxi", "Transporte público"],
            [
                "Quién conduce",
                "Nivel SAE alcanzable hoy",
                "Disponibilidad geográfica",
                "Coste aproximado",
                "Supervisor humano",
                "Ejemplo real con fuente",
            ],
        )
        self.assertIn('hreflang="en" href=', response.text)
        self.assertIn("/en/comparator/", response.text)

    def test_english_comparator_route(self):
        response = self._assert_page(
            "/en/comparator/",
            "en",
            ["Private car", "Robotaxi", "Public transport"],
            [
                "Who drives",
                "SAE level achievable today",
                "Geographic availability",
                "Approximate cost",
                "Human supervisor",
                "Real example with source",
            ],
        )
        self.assertIn("/es/comparador/", response.text)

    def test_uk_l3_claim_uses_official_list_and_does_not_claim_sale(self):
        fila = next(f for f in cargar_comparador(DEFAULT_COMPARADOR_PATH).filas if f.id == "disponibilidad_geografica")
        self.assertIn("gov.uk", fila.fuente)
        self.assertEqual(fila.catalogo_id, "uk-dft-self-driving-vehicles-list")
        self.assertIn("no hay vehículos de conducción automatizada listados", fila.particular.es)
        self.assertIn("no self-driving vehicles are listed", fila.particular.en)
        nivel = next(f for f in cargar_comparador(DEFAULT_COMPARADOR_PATH).filas if f.id == "nivel_sae")
        self.assertNotIn("Reino Unido", nivel.particular.es)
        self.assertNotIn("United Kingdom", nivel.particular.en)

    def test_private_car_is_never_called_autonomous_without_l2_l3_qualifier(self):
        for path in ("/es/comparador/", "/en/comparator/"):
            text = self.client.get(path).text
            table = TABLE_RE.search(text).group(1)
            # La columna del coche particular nunca promete un coche autónomo.
            particular_cells = [
                CELL_RE.findall(row)[0]
                for row in ROW_RE.findall(table)
                if CELL_RE.findall(row)
            ]
            self.assertTrue(particular_cells)
            for cell in particular_cells:
                if "autónom" in cell.lower() or "autonom" in cell.lower():
                    self.fail(f"celda de coche particular sin matiz L2+/L3: {cell}")


if __name__ == "__main__":
    unittest.main()
