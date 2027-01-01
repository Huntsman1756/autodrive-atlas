"""Shareable monthly figure: /compartir.json and the fixed /compartir/ page.

The figure comes from the stored official NHTSA SGO incident reports: the number
of distinct incidents (Same Incident ID) recorded in the newest closed month.
The current month is never published.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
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
NHTSA_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def _month(record: dict[str, Any], field: str = "Incident Date") -> str:
    """Month as YYYY-MM from an ISO date or from NHTSA's own "OCT-2026"; empty when unknown."""
    value = str(record.get("payload", {}).get(field) or "").strip().upper()
    if re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", value):
        return value[:7]
    match = re.fullmatch(r"([A-Z]{3})-(\d{4})", value)
    if match and match.group(1) in NHTSA_MONTHS:
        return f"{match.group(2)}-{NHTSA_MONTHS.index(match.group(1)) + 1:02d}"
    return ""


def monthly_figure(records: Iterable[dict[str, Any]], *, today: date | None = None) -> dict[str, Any] | None:
    """Count distinct incidents of the newest closed month present in the official reports.

    Monthly reports about a month are filed during the next one, so a month is closed
    only once the data holds reports submitted after it.
    """
    now = today if today is not None else datetime.now(UTC).date()
    current_month = f"{now.year:04d}-{now.month:02d}"
    submitted = ""
    per_month: dict[str, set[str]] = {}
    for record in records:
        payload = record.get("payload", {})
        submitted = max(submitted, _month(record, "Report Submission Date"))
        month = _month(record)
        if not month or month >= current_month:
            continue
        incident = str(payload.get(SAME_INCIDENT_ID) or payload.get(REPORT_ID) or "").strip()
        if incident:
            per_month.setdefault(month, set()).add(incident)
    closed = [month for month in per_month if month < (submitted or current_month)]
    if not closed:
        return None
    mes = max(closed)
    return {"mes": mes, "cifras": {"incidentes": len(per_month[mes])}}


def build_share(
    records: Iterable[dict[str, Any]], *, base_url: str, today: date | None = None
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
        "con conducción automatizada o asistida en sus informes SGO."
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
        "en los informes SGO de la NHTSA (ADS y ADAS). Un mes se publica cuando la NHTSA ya ha recibido partes "
        "del mes siguiente; puede corregirlo después.</p>\n"
        f'<p>Fuente: <a href="{escape(collector.NHTSA_SGO_URLS[0])}">{escape(data["fuente"])}</a></p>\n'
        f'<p>Fichero: <a href="{escape(base_url)}/compartir.json">compartir.json</a></p>'
    )
    return web.render_page(
        title="Dato del mes para compartir",
        body=body,
        lang="es",
        paths={"es": PAGE_PATH, "en": PAGE_PATH},
    )
