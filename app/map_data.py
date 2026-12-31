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
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, field_validator

DEFAULT_MAP_PATH = Path(__file__).resolve().parent.parent / "data" / "map_countries.json"
# Vendored `world-atlas` countries-110m TopoJSON (ISC, see data/world-atlas-LICENSE.txt).
DEFAULT_WORLD_ATLAS_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "world-atlas-countries-110m.json"
)

NIVELES = frozenset({"L2+", "L3", "L4"})
REQUIRED_ISOS = frozenset({"CN", "GB", "US", "JP", "DE", "ES", "FR", "AE"})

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


def cargar_topojson(path: Path | str = DEFAULT_WORLD_ATLAS_PATH) -> tuple[dict[str, object], ...]:
    """Load the local world-atlas TopoJSON and return its country geometries."""
    topo = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(topo, dict) or topo.get("type") != "Topology":
        raise ValueError("world-atlas file must be a TopoJSON Topology")
    objects = topo.get("objects")
    if not isinstance(objects, dict) or "countries" not in objects:
        raise ValueError("world-atlas TopoJSON must expose a countries object")
    geometrias = objects["countries"].get("geometries")
    if not isinstance(geometrias, list) or not geometrias:
        raise ValueError("world-atlas TopoJSON must carry country geometries")
    return tuple(geometrias)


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
