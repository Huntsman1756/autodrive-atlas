import copy
import json
import unittest
from datetime import date

from app import portada
from app.calendar import HitoCalendario
from app.catalog import DEFAULT_CATALOG_PATH, Catalog, CatalogEntry

RAW = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))


def catalog_with_all(status: str) -> Catalog:
    raw = copy.deepcopy(RAW)
    for entry in raw["entries"]:
        entry["payload"]["status"] = status
    return Catalog.model_validate(raw)


def catalog_without(jurisdiction: str) -> Catalog:
    # The catalog validator requires every jurisdiction, so the fixture drops entries directly.
    entries = tuple(
        CatalogEntry.model_validate(e)
        for e in RAW["entries"]
        if e["payload"]["jurisdiction"] != jurisdiction
    )
    return Catalog.model_construct(catalog_version=RAW["catalog_version"], entries=entries)


def hito(
    titulo: str, *, fecha: str | None = None, fecha_aprox: str | None = None
) -> HitoCalendario:
    return HitoCalendario(
        titulo=titulo,
        titulo_en=titulo,
        fecha=fecha,
        fecha_aprox=fecha_aprox,
        region="UNECE",
        estado="confirmado",
        fuente="https://www.unece.org/",
        resumen_es="resumen",
        resumen_en="summary",
        catalogo_id="unece-wp29-ads-regulations",
    )


class ClasificarPaisesTest(unittest.TestCase):
    def test_every_catalog_status_maps_to_its_road_segment(self):
        esperado = {
            "pilot": "pruebas",
            "adopted": "norma",
            "framework": "norma",
            "in_force": "legal",
        }
        for status, tramo in esperado.items():
            with self.subTest(status=status):
                carretera = portada.clasificar_paises(catalog_with_all(status))
                self.assertEqual(getattr(carretera, tramo), portada.SITIOS)
                for otro in portada.TRAMOS:
                    if otro != tramo:
                        self.assertEqual(getattr(carretera, otro), ())
                self.assertEqual(carretera.sin_dato, ())
                self.assertEqual(portada.tramo_de_estado(status), tramo)

    def test_unknown_or_empty_status_maps_to_no_segment(self):
        for estado in (None, "", "unknown"):
            with self.subTest(estado=estado):
                self.assertIsNone(portada.tramo_de_estado(estado))

    def test_real_catalog_splits_the_nine_sites_and_keeps_unverified_out(self):
        carretera = portada.clasificar_paises(Catalog.model_validate(RAW))
        self.assertEqual(carretera.pruebas, ("ES", "KR", "SG"))
        self.assertEqual(carretera.norma, ("UK", "CN"))
        self.assertEqual(carretera.legal, ("DE", "FR", "JP", "US-CA"))
        self.assertEqual(carretera.sin_dato, ())

    def test_country_without_data_stays_out_of_every_segment(self):
        carretera = portada.clasificar_paises(catalog_without("KR"))
        self.assertEqual(carretera.sin_dato, ("KR",))
        for tramo in portada.TRAMOS:
            self.assertNotIn("KR", getattr(carretera, tramo))

    def test_unverified_records_count_as_no_data(self):
        raw = copy.deepcopy(RAW)
        for entry in raw["entries"]:
            if entry["payload"]["jurisdiction"] == "SG":
                entry["provenance"]["verificado"] = False
        carretera = portada.clasificar_paises(Catalog.model_validate(raw))
        self.assertEqual(carretera.sin_dato, ("SG",))


class FraseEntradaTest(unittest.TestCase):
    def test_exact_sentence_in_spanish_and_english(self):
        carretera = portada.clasificar_paises(Catalog.model_validate(RAW))
        self.assertEqual(
            portada.frase_entrada(carretera, "es"),
            "Depende del país. En cuatro de los nueve sitios que seguimos ya es legal, "
            "siempre con condiciones.",
        )
        self.assertEqual(
            portada.frase_entrada(carretera, "en"),
            "It depends on the country. In four of the nine places we follow it is already "
            "legal, always with conditions.",
        )

    def test_country_without_data_is_not_counted(self):
        carretera = portada.clasificar_paises(catalog_without("KR"))
        self.assertIn("En cuatro de los ocho sitios", portada.frase_entrada(carretera, "es"))
        self.assertIn("In four of the eight places", portada.frase_entrada(carretera, "en"))


class FechaComprobacionTest(unittest.TestCase):
    def test_uses_the_latest_verified_at_from_the_catalog(self):
        raw = copy.deepcopy(RAW)
        for entry in raw["entries"]:
            entry["provenance"]["verified_at"] = "2026-12-20"
        raw["entries"][0]["provenance"]["verified_at"] = "2026-12-31T10:15:00Z"
        self.assertEqual(
            portada.fecha_comprobacion(Catalog.model_validate(raw)), date(2026, 12, 31)
        )

    def test_real_catalog_check_date(self):
        self.assertEqual(
            portada.fecha_comprobacion(Catalog.model_validate(RAW)), date(2026, 12, 31)
        )


class ProximosCambiosTest(unittest.TestCase):
    HITOS = (
        hito("Pasada", fecha="2026-06-24"),
        hito("Hoy", fecha="2026-12-31"),
        hito("Primera", fecha="2027-03-01"),
        hito("Semestre", fecha_aprox="2.º semestre 2027"),
        hito("Año", fecha_aprox="2027"),
        hito("Cuarta", fecha="2028-01-01"),
    )

    def test_returns_only_the_three_next_dates_strictly_after_today(self):
        cambios = portada.proximos_cambios(date(2026, 12, 31), self.HITOS)
        self.assertEqual([h.titulo for h in cambios], ["Año", "Primera", "Semestre"])
        self.assertNotIn("Pasada", [h.titulo for h in cambios])
        self.assertNotIn("Hoy", [h.titulo for h in cambios])

    def test_past_dates_never_show_even_when_fewer_than_three_remain(self):
        cambios = portada.proximos_cambios(date(2027, 4, 1), self.HITOS)
        self.assertEqual([h.titulo for h in cambios], ["Año", "Semestre", "Cuarta"])
        self.assertNotIn("Primera", [h.titulo for h in cambios])


class TextosTest(unittest.TestCase):
    def assert_parallel_texts(self, es, en, path=""):
        self.assertEqual(set(es), set(en), path or "root")
        for key, value in es.items():
            sub = f"{path}.{key}"
            self.assertEqual(type(value), type(en[key]), sub)
            if isinstance(value, dict):
                self.assert_parallel_texts(value, en[key], sub)
            elif isinstance(value, (list, tuple)):
                self.assertEqual(len(value), len(en[key]), sub)
                for a, b in zip(value, en[key]):
                    self.assertTrue(str(a).strip() and str(b).strip(), sub)
                    if isinstance(a, dict):
                        self.assert_parallel_texts(a, b, sub)
            else:
                self.assertTrue(str(value).strip(), sub)
                self.assertTrue(str(en[key]).strip(), sub)

    def test_both_languages_have_every_text_filled_in(self):
        self.assert_parallel_texts(portada.TEXTOS["es"], portada.TEXTOS["en"])
        for lang in ("es", "en"):
            textos = portada.TEXTOS[lang]
            self.assertEqual(set(textos["tramos"]), set(portada.TRAMOS))
            self.assertEqual(set(textos["sitios"]), set(portada.SITIOS))
            self.assertEqual(set(textos["estados"]), {"confirmado", "previsto"})

    def test_dates_and_country_names_do_not_mix_languages(self):
        self.assertEqual(
            portada.formatear_fecha(date(2026, 12, 31), "es"), "31 de diciembre de 2026"
        )
        self.assertEqual(portada.formatear_fecha(date(2026, 12, 31), "en"), "31 December 2026")
        exacto = hito("Exacto", fecha="2027-07-01")
        self.assertEqual(portada.formatear_hito(exacto, "es"), "1 jul 2027")
        self.assertEqual(portada.formatear_hito(exacto, "en"), "1 Jul 2027")
        semestre = hito("Semestre", fecha_aprox="2.º semestre 2027")
        self.assertEqual(portada.formatear_hito(semestre, "es"), "2.º semestre 2027")
        self.assertEqual(portada.formatear_hito(semestre, "en"), "Second half of 2027")
        ano = hito("Año", fecha_aprox="2027")
        self.assertEqual(portada.formatear_hito(ano, "es"), "Durante 2027")
        self.assertEqual(portada.formatear_hito(ano, "en"), "During 2027")
        self.assertEqual(portada.TEXTOS["es"]["sitios"]["UK"], "Reino Unido")
        self.assertEqual(portada.TEXTOS["en"]["sitios"]["UK"], "United Kingdom")
