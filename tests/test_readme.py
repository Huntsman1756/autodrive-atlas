"""El README y CONTRIBUTING describen los datos y países que el repo sirve de verdad."""

import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from app import main, storage
from app.map_data import DEFAULT_MAP_PATH, cargar_paises, paises_como_csv

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
CONTRIBUTING = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")


def test_readme_links_only_existing_data_routes():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = str(Path(tmp) / "readme.db")

        def override_conn():
            conn = storage.connect(db_path)
            try:
                yield conn
            finally:
                conn.close()

        main.app.dependency_overrides[main.get_conn] = override_conn
        try:
            client = TestClient(main.app)
            for path in (
                "/data/paises.json",
                "/data/paises.csv",
                "/estado.json",
                "/api/v1/records",
                "/llms.txt",
            ):
                assert path in README
                assert client.get(path).status_code == 200
        finally:
            main.app.dependency_overrides.clear()


def test_readme_documents_every_csv_field_in_order():
    header = paises_como_csv(cargar_paises(DEFAULT_MAP_PATH)).splitlines()[0].split(",")
    positions = [README.find(f"`{field}`") for field in header]
    assert -1 not in positions
    assert positions == sorted(positions)


def test_readme_lists_every_country_the_map_covers():
    paises = cargar_paises(DEFAULT_MAP_PATH)
    for pais in paises:
        assert pais.nombre_es in README
    assert f"**{len(paises)} países**" in README


def test_readme_and_contributing_keep_code_licence_separate_from_data():
    assert "MIT" in README and "no**\n  los datos de terceros" in README
    assert "ISC" in README
    assert "dominio público" in README


def test_contributing_explains_official_source_and_how_to_run_tests():
    assert "fuente_oficial" in CONTRIBUTING
    assert "documento oficial" in CONTRIBUTING
    assert "pytest" in CONTRIBUTING
