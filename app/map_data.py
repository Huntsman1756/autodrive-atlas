"""Master country dataset for the interactive map and open data endpoints.

Each record carries an ISO-3166 alpha-2 code, the Spanish and English names, the
autonomous driving level reached (L2+/L3/L4), whether commercial robotaxis operate
and the official source URL, as documented in docs/autopilot/estudio.md.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Literal, NamedTuple
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, field_validator

DEFAULT_MAP_PATH = Path(__file__).resolve().parent.parent / "data" / "map_countries.json"
# Vendored `world-atlas` countries-110m TopoJSON (ISC, see data/world-atlas-LICENSE.txt).
DEFAULT_WORLD_ATLAS_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "world-atlas-countries-110m.json"
)

NIVELES = frozenset({"L2+", "L3", "L4"})
REQUIRED_ISOS = frozenset({"CN", "GB", "US", "JP", "DE", "ES", "FR", "AE"})
# ISO-3166 numeric ids used by the vendored world-atlas TopoJSON geometries.
ISO_NUMERICO = {
    "CN": "156",
    "US": "840",
    "GB": "826",
    "JP": "392",
    "DE": "276",
    "ES": "724",
    "FR": "250",
    "AE": "784",
}
SVG_ANCHO = 720
SVG_ALTO = 360


class GeometriaSvg(NamedTuple):
    id: str
    nombre: str
    path: str

ISO_ALPHA2 = frozenset(
    """
AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ
CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO
FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE
JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO
MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW
PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM
TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW
""".split()
)


class PaisMapa(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    iso: str
    nombre_es: str
    nombre_en: str
    nivel: Literal["L2+", "L3", "L4"]
    robotaxi_comercial: bool
    fuente_oficial: str

    @field_validator("iso")
    @classmethod
    def check_iso(cls, value: str) -> str:
        if value not in ISO_ALPHA2:
            raise ValueError(f"invalid ISO-3166 alpha-2 code: {value}")
        return value

    @field_validator("nombre_es", "nombre_en")
    @classmethod
    def check_non_empty(cls, value: str, info) -> str:
        text = value.strip()
        if not text:
            raise ValueError(f"{info.field_name} is required")
        return text

    @field_validator("fuente_oficial")
    @classmethod
    def check_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError(f"fuente_oficial must be an https URL: {value}")
        return value


def _geometrias_topojson(topo: object) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not isinstance(topo, dict) or topo.get("type") != "Topology":
        raise ValueError("world-atlas file must be a TopoJSON Topology")
    objects = topo.get("objects")
    if not isinstance(objects, dict) or "countries" not in objects:
        raise ValueError("world-atlas TopoJSON must expose a countries object")
    geometrias = objects["countries"].get("geometries")
    if not isinstance(geometrias, list) or not geometrias:
        raise ValueError("world-atlas TopoJSON must carry country geometries")
    return topo, geometrias


def cargar_topojson(path: Path | str = DEFAULT_WORLD_ATLAS_PATH) -> tuple[dict[str, object], ...]:
    """Load the local world-atlas TopoJSON and return its country geometries."""
    _, geometrias = _geometrias_topojson(json.loads(Path(path).read_text(encoding="utf-8")))
    return tuple(geometrias)


def topojson_a_svg(topo: object) -> tuple[GeometriaSvg, ...]:
    """Project every world-atlas country geometry into an SVG path (no network, no dependencies)."""
    topo, geometrias = _geometrias_topojson(topo)
    transform = topo.get("transform")
    arcs = topo.get("arcs")
    if not isinstance(transform, dict) or not isinstance(arcs, list):
        raise ValueError("world-atlas TopoJSON must carry transform and arcs")
    scale_x, scale_y = transform["scale"]
    translate_x, translate_y = transform["translate"]
    arcos: list[list[tuple[float, float]]] = []
    for arco in arcs:
        x = y = 0.0
        puntos: list[tuple[float, float]] = []
        for dx, dy in arco:
            x += dx
            y += dy
            lon = x * scale_x + translate_x
            lat = y * scale_y + translate_y
            puntos.append(
                (
                    round((lon + 180) / 360 * SVG_ANCHO, 1),
                    round((90 - lat) / 180 * SVG_ALTO, 1),
                )
            )
        arcos.append(puntos)

    def anillo(indices: list[int]) -> str:
        puntos: list[tuple[float, float]] = []
        for indice in indices:
            puntos.extend(reversed(arcos[~indice]) if indice < 0 else arcos[indice])
        if not puntos:
            return ""
        # Rings that cross the antimeridian (longitude jump > 180°, i.e. more than half the
        # map width) are cut into separate closed subpaths instead of drawing a ray across.
        tramos: list[list[tuple[float, float]]] = [[puntos[0]]]
        for x, y in puntos[1:]:
            if abs(x - tramos[-1][-1][0]) > SVG_ANCHO / 2:
                tramos.append([(x, y)])
            else:
                tramos[-1].append((x, y))
        return "".join(
            f"M{tramo[0][0]:g},{tramo[0][1]:g}" + "".join(f"L{x:g},{y:g}" for x, y in tramo[1:]) + "Z"
            for tramo in tramos
            if len(tramo) > 1
        )

    resultado: list[GeometriaSvg] = []
    for geometria in geometrias:
        poligonos = geometria["arcs"] if geometria.get("type") == "MultiPolygon" else [geometria["arcs"]]
        path = "".join(anillo(anillo_idx) for poligono in poligonos for anillo_idx in poligono)
        propiedades = geometria.get("properties") or {}
        nombre = str(propiedades.get("name") or geometria.get("id") or "?")
        resultado.append(GeometriaSvg(id=str(geometria.get("id") or ""), nombre=nombre, path=path))
    return tuple(resultado)


def cargar_mapa_svg(path: Path | str = DEFAULT_WORLD_ATLAS_PATH) -> tuple[GeometriaSvg, ...]:
    """Decode the local world-atlas TopoJSON file into SVG paths and country names."""
    return topojson_a_svg(json.loads(Path(path).read_text(encoding="utf-8")))


def cargar_paises(path: Path | str = DEFAULT_MAP_PATH) -> tuple[PaisMapa, ...]:
    """Load and validate the country dataset, requiring the studied countries."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("map_countries.json must be a JSON array")
    paises = tuple(PaisMapa.model_validate(item) for item in raw)
    isos = [pais.iso for pais in paises]
    if len(set(isos)) != len(isos):
        raise ValueError("duplicate country iso code")
    missing = sorted(REQUIRED_ISOS - set(isos))
    if missing:
        raise ValueError(f"map dataset missing required countries: {missing}")
    return paises


CAMPOS = ("iso", "nombre_es", "nombre_en", "nivel", "robotaxi_comercial", "fuente_oficial")

# Localised labels shared by the accessible table and the interactive country card,
# so the SVG data-* attributes and the table can never drift apart.
RESPONSABLE_POR_NIVEL: dict[str, dict[str, str]] = {
    "es": {
        "L2+": "Conductor humano",
        "L3": "Conductor humano (debe retomar el control)",
        "L4": "Operador autorizado",
    },
    "en": {
        "L2+": "Human driver",
        "L3": "Human driver (must take over)",
        "L4": "Authorised operator",
    },
}
ROBOTAXI_LABEL: dict[str, dict[bool, str]] = {
    "es": {True: "Sí", False: "No"},
    "en": {True: "Yes", False: "No"},
}


def atributos_pais(pais: PaisMapa, lang: str = "es") -> dict[str, str]:
    """The data-* attributes each SVG path carries, enough to build the country card."""
    if lang not in RESPONSABLE_POR_NIVEL:
        raise ValueError(f"unsupported language: {lang}")
    return {
        "data-country": pais.nombre_es if lang == "es" else pais.nombre_en,
        "data-nivel": pais.nivel,
        "data-robotaxis": ROBOTAXI_LABEL[lang][pais.robotaxi_comercial],
        "data-responsable": RESPONSABLE_POR_NIVEL[lang][pais.nivel],
        "data-fuente": pais.fuente_oficial,
    }


def paises_como_dicts(paises: tuple[PaisMapa, ...]) -> list[dict[str, object]]:
    return [pais.model_dump() for pais in paises]


def paises_como_csv(paises: tuple[PaisMapa, ...]) -> str:
    """CSV with the same fields as the JSON rows, header included."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CAMPOS)
    for pais in paises:
        row = pais.model_dump()
        writer.writerow([str(row[campo]).lower() if isinstance(row[campo], bool) else row[campo] for campo in CAMPOS])
    return buffer.getvalue()
