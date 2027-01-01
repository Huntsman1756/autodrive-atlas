"""Comparison dataset: private car vs. robotaxi vs. public transport.

Each row states one dimension of the comparison in Spanish and English for the
three options, plus the official source URL backing it and, when it exists, the
matching entry in data/catalog.json.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, field_validator

from app.catalog import DEFAULT_CATALOG_PATH, load_catalog

DEFAULT_COMPARADOR_PATH = Path(__file__).resolve().parent.parent / "data" / "comparador.json"

REQUIRED_COLUMNS = ("particular", "robotaxi", "transporte_publico")
REQUIRED_ROWS = (
    "quien_conduce",
    "nivel_sae",
    "disponibilidad_geografica",
    "coste_aproximado",
    "supervisor_humano",
    "ejemplo_real",
)


class Texto(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    es: str
    en: str

    @field_validator("es", "en")
    @classmethod
    def check_non_empty(cls, value: str, info) -> str:
        text = value.strip()
        if not text:
            raise ValueError(f"{info.field_name} is required")
        return text


class Columna(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Literal["particular", "robotaxi", "transporte_publico"]
    es: str
    en: str


class FilaComparador(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    etiqueta: Texto
    particular: Texto
    robotaxi: Texto
    transporte_publico: Texto
    fuente: str
    catalogo_id: str | None = None
    verificado: bool = True

    @field_validator("fuente")
    @classmethod
    def check_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError(f"fuente must be an https URL: {value}")
        return value


class Comparador(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    columnas: tuple[Columna, ...]
    filas: tuple[FilaComparador, ...]


def cargar_comparador(path: Path | str = DEFAULT_COMPARADOR_PATH) -> Comparador:
    """Load and validate the comparison dataset against the catalog ids."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    comparador = Comparador.model_validate(raw)
    columnas = tuple(columna.id for columna in comparador.columnas)
    if columnas != REQUIRED_COLUMNS:
        raise ValueError(f"comparador columns must be {REQUIRED_COLUMNS}, got {columnas}")
    filas = tuple(fila.id for fila in comparador.filas)
    missing = [row for row in REQUIRED_ROWS if row not in filas]
    if missing:
        raise ValueError(f"comparador dataset missing required rows: {missing}")
    known = {entry.payload.id for entry in load_catalog(DEFAULT_CATALOG_PATH).entries}
    for fila in comparador.filas:
        if fila.catalogo_id is not None and fila.catalogo_id not in known:
            raise ValueError(f"catalogo_id not found in catalog.json: {fila.catalogo_id}")
    return comparador
