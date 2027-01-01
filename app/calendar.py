"""Regulatory calendar dataset for 2027 milestones.

Each milestone carries a verified title, a date or approximate date, region,
status (confirmed/expected) and the official source URL. Approximate dates are
resolved to date ranges so the page and its JSON-LD can be sorted and compared.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

DEFAULT_CALENDAR_PATH = Path(__file__).resolve().parent.parent / "data" / "calendar_2027.json"

REQUIRED_REGIONS = frozenset({"China", "Reino Unido", "UNECE", "Unión Europea y España", "Japón", "Estados Unidos"})

_YEAR = re.compile(r"(20\d{2})")


def resolver_rango(fecha: str | None, fecha_aprox: str | None) -> tuple[date, date]:
    """Resolve an exact date or an approximate text like '2.º semestre 2027' to a range."""
    if fecha:
        day = date.fromisoformat(fecha)
        return day, day
    text = (fecha_aprox or "").strip().lower()
    match = _YEAR.search(text)
    if not match:
        raise ValueError(f"fecha_aprox must include a year: {fecha_aprox!r}")
    year = int(match.group(1))
    if "semestre" in text:
        second = "2" in text or "segundo" in text
        return (
            date(year, 7 if second else 1, 1),
            date(year, 12 if second else 6, 31),
        )
    if "trimestre" in text:
        quarter = next((i for i in range(1, 5) if str(i) in text or _ORDINAL[i] in text), None)
        if quarter is None:
            raise ValueError(f"unrecognized quarter in fecha_aprox: {fecha_aprox!r}")
        start_month = 3 * (quarter - 1) + 1
        end_month = start_month + 2
        end_day = 31 if end_month in (3, 12) else 30
        return date(year, start_month, 1), date(year, end_month, end_day)
    return date(year, 1, 1), date(year, 12, 31)


_ORDINAL = {1: "primer", 2: "segundo", 3: "tercer", 4: "cuarto"}


class HitoCalendario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    titulo: str
    titulo_en: str
    fecha: str | None = None
    fecha_aprox: str | None = None
    region: str
    estado: Literal["confirmado", "previsto"]
    fuente: str
    resumen_es: str
    resumen_en: str
    catalogo_id: str | None = None
    verificado: bool = True

    @field_validator("titulo", "titulo_en", "region", "resumen_es", "resumen_en")
    @classmethod
    def check_non_empty(cls, value: str, info) -> str:
        text = value.strip()
        if not text:
            raise ValueError(f"{info.field_name} is required")
        return text

    @field_validator("fuente")
    @classmethod
    def check_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError(f"fuente must be an https URL: {value}")
        return value

    @model_validator(mode="after")
    def check_date(self) -> "HitoCalendario":
        if bool(self.fecha) == bool(self.fecha_aprox):
            raise ValueError("exactly one of fecha or fecha_aprox is required")
        resolver_rango(self.fecha, self.fecha_aprox)
        return self


def rango_fechas(hito: HitoCalendario) -> tuple[date, date]:
    return resolver_rango(hito.fecha, hito.fecha_aprox)


def cargar_calendario(path: Path | str = DEFAULT_CALENDAR_PATH) -> tuple[HitoCalendario, ...]:
    """Load, validate and sort milestones by their resolved start date."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("calendar_2027.json must be a JSON array")
    hitos = [HitoCalendario.model_validate(item) for item in raw]
    regions = {hito.region for hito in hitos}
    missing = sorted(REQUIRED_REGIONS - regions)
    if missing:
        raise ValueError(f"calendar dataset missing required regions: {missing}")
    from app.catalog import load_catalog

    known = {entry.payload.id for entry in load_catalog().entries}
    for hito in hitos:
        if hito.catalogo_id is not None and hito.catalogo_id not in known:
            raise ValueError(f"catalogo_id not found in catalog.json: {hito.catalogo_id}")
        if hito.catalogo_id is None:
            raise ValueError(f"calendar milestone missing catalogo_id: {hito.titulo}")
    return tuple(sorted(hitos, key=lambda h: (rango_fechas(h)[0], rango_fechas(h)[1], h.titulo)))
