"""Shareable monthly figure: /compartir.json and the fixed /compartir/ page.

The figure comes from the stored official NHTSA SGO incident reports: the number
of distinct incidents (Same Incident ID) recorded in the newest closed month.
The current month is never published.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from html import escape
from typing import Any

from app import collector, web
from app.collector import REPORT_ID, SAME_INCIDENT_ID

PAGE_PATH = "/compartir/"
MONTH_NAMES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)
SOURCE_NAME = "NHTSA SGO — informes de incidentes ADS y ADAS"
MAX_TEXT_CHARS = 280


def _month(record: dict[str, Any]) -> str:
    return str(record.get("payload", {}).get("Incident Date", "")).strip()[:7]


def monthly_figure(records: list[dict[str, Any]], *, today: date | None = None) -> dict[str, Any] | None:
    """Count distinct incidents of the newest closed month present in the official reports."""
    now = today if today is not None else datetime.now(UTC).date()
    current_month = f"{now.year:04d}-{now.month:02d}"
    per_month: dict[str, set[str]] = {}
    for record in records:
        payload = record.get("payload", {})
        month = _month(record)
        if len(month) != 7 or month >= current_month:
            continue
        incident = str(payload.get(SAME_INCIDENT_ID) or payload.get(REPORT_ID) or "").strip()
        if incident:
            per_month.setdefault(month, set()).add(incident)
    if not per_month:
        return None
    mes = max(per_month)
    return {"mes": mes, "cifras": {"incidentes": len(per_month[mes])}}


def build_share(
    records: list[dict[str, Any]], *, base_url: str, today: date | None = None
) -> dict[str, Any] | None:
    """Build the five-field /compartir.json payload, or None when no month is closed yet."""
    figure = monthly_figure(records, today=today)
    if figure is None:
        return None
    mes = figure["mes"]
    year, month = int(mes[:4]), int(mes[5:7])
    count = figure["cifras"]["incidentes"]
    noun = "incidente" if count == 1 else "incidentes"
    texto = (
        f"En {MONTH_NAMES[month - 1]} de {year}, la NHTSA registró {count} {noun} "
        "de conducción autónoma en sus informes SGO."
    )
    return {
        "mes": mes,
        "texto": texto,
        "url": f"{base_url}{PAGE_PATH}",
        "fuente": f"{SOURCE_NAME} ({', '.join(collector.NHTSA_SGO_URLS)})",
        "cifras": figure["cifras"],
    }


def render_page(data: dict[str, Any], *, base_url: str) -> str:
    """Server-rendered fixed page with the same text, number, date, method and source."""
    cifras = "".join(
        f'<li>{escape(name)}: <strong>{value}</strong></li>' for name, value in data["cifras"].items()
    )
    body = (
        f'<p id="texto">{escape(data["texto"])}</p>\n'
        f'<p>Mes del dato: <strong id="mes">{escape(data["mes"])}</strong></p>\n'
        f'<ul id="cifras">{cifras}</ul>\n'
        "<h2>Cómo se calcula</h2>\n"
        "<p>Cuenta los incidentes distintos (Same Incident ID) con fecha en el último mes cerrado "
        "en los informes SGO de la NHTSA (ADS y ADAS). El mes en curso no se publica.</p>\n"
        f'<p>Fuente: <a href="{escape(collector.NHTSA_SGO_URLS[0])}">{escape(data["fuente"])}</a></p>\n'
        f'<p>Fichero: <a href="{escape(base_url)}/compartir.json">compartir.json</a></p>'
    )
    return web.render_page(
        title="Dato del mes para compartir",
        body=body,
        lang="es",
        paths={"es": PAGE_PATH, "en": PAGE_PATH},
    )
