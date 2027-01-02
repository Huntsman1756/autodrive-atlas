"""Published source status: freshness and outage alerts for every official source.

/estado and /estado.json are served from this module. A source is stale when its
last verification is older than FRESH_AFTER_DAYS, and down when its latest
recorded collector check failed (see storage.record_source_check).
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from html import escape
from typing import Any

from app import collector, marco, storage
from app.catalog import Catalog, load_catalog

FRESH_AFTER_DAYS = 30
SLUG_RE = re.compile(r"[^a-z0-9]+")
STATE_LABELS = {
    "es": {
        "ok": "correcto",
        "stale": "frescura caducada",
        "down": "fuente caída",
        "changed": "documento oficial cambiado",
        "unknown": "sin verificar",
    },
    "en": {
        "ok": "correct",
        "stale": "stale",
        "down": "source down",
        "changed": "official document changed",
        "unknown": "unverified",
    },
}
OVERALL_LABELS = {
    "es": {"ok": "correcto", "alert": "con alertas"},
    "en": {"ok": "OK", "alert": "with alerts"},
}
# Official authority names as they are shown; the source name itself never changes.
AUTHORITY_LABELS: dict[str, dict[str, str]] = {
    "es": {
        "DGT (Spain)": "DGT (España)",
        "Legifrance (France)": "Legifrance (Francia)",
        "MLIT (Japan)": "MLIT (Japón)",
        "NPA (Japan)": "NPA (Japón)",
        "MOLIT (South Korea)": "MOLIT (Corea del Sur)",
        "LTA (Singapore)": "LTA (Singapur)",
        "Department for Transport / CCAV (UK)": "Department for Transport / CCAV (Reino Unido)",
        "UK Parliament / legislation.gov.uk": "Parlamento del Reino Unido / legislation.gov.uk",
        "European Union (EUR-Lex)": "Unión Europea (EUR-Lex)",
        "NHTSA (US Federal)": "NHTSA (EEUU federal)",
        "ITC (United Arab Emirates)": "ITC (Emiratos Árabes Unidos)",
    },
    "en": {},
}
COLLECTOR_LABELS: dict[str, dict[str, str]] = {
    collector.NHTSA_SGO_URLS[0]: {
        "es": "NHTSA SGO — informes de incidentes ADS",
        "en": "NHTSA SGO — ADS crash reports",
    },
    collector.NHTSA_SGO_URLS[1]: {
        "es": "NHTSA SGO — informes de incidentes ADAS",
        "en": "NHTSA SGO — ADAS crash reports",
    },
}
COLLECTOR_NAMES: dict[str, str] = {
    url: labels["es"] for url, labels in COLLECTOR_LABELS.items()
}
TEXT: dict[str, dict[str, str]] = {
    "es": {
        "status_title": "Estado de las fuentes — AutoDrive Atlas",
        "heading": "Estado de las fuentes",
        "overall": "Estado general",
        "updated": "Actualizado",
        "generated": "Generado",
        "max_freshness": "Frescura máxima",
        "days": "días",
        "source": "Fuente",
        "authority": "Autoridad",
        "url": "URL",
        "last_verification": "Última verificación",
        "days_column": "Días",
        "state": "Estado",
        "alerts": "Alertas",
        "no_alerts": "Sin alertas: todas las fuentes están dentro del plazo de frescura.",
    },
    "en": {
        "status_title": "Source status — AutoDrive Atlas",
        "heading": "Source status",
        "overall": "Overall status",
        "updated": "Updated",
        "source": "Source",
        "last_verification": "Last verification",
        "state": "State",
    },
}
MONTHS_EN = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)


def authority_label(name: str, lang: str = "es") -> str:
    """How an official authority is shown in each language."""
    return AUTHORITY_LABELS.get(lang, {}).get(name, name)


def source_label(source: dict[str, Any], lang: str = "es") -> str:
    labels = COLLECTOR_LABELS.get(source["url"])
    return labels[lang] if labels else authority_label(source["authority"], lang)


def _display_date(value: str | None, lang: str = "es", with_time: bool = False) -> str:
    if not value:
        return "—"
    match = re.fullmatch(
        r"(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2})(?::\d{2})?(?:[+-]\d{2}:?\d{2}|Z)?)?",
        value,
    )
    if not match:
        return value
    year, month, day, hour, minute = match.groups()
    shown = (
        f"{day}/{month}/{year}"
        if lang == "es"
        else f"{int(day)} {MONTHS_EN[int(month) - 1]} {year}"
    )
    if with_time and hour and minute:
        return f"{shown} {hour}:{minute} UTC"
    return shown


def _time_cell(value: str | None, lang: str = "es", with_time: bool = False) -> str:
    if not value:
        return "—"
    return (
        f'<time datetime="{escape(value)}">'
        f"{escape(_display_date(value, lang, with_time))}</time>"
    )


def slugify(value: str) -> str:
    return SLUG_RE.sub("-", value.lower()).strip("-")


def _unique_id(base: str, used: set[str]) -> str:
    candidate, suffix = base or "source", 2
    while candidate in used:
        candidate = f"{base}-{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def _newest(left: str | None, right: str | None) -> str | None:
    if left is None:
        return right
    if right is None:
        return left
    return left if left >= right else right


def _catalog_sources(catalog: Catalog) -> dict[str, dict[str, Any]]:
    """One source per official URL referenced by the regulatory catalog."""
    sources: dict[str, dict[str, Any]] = {}
    used: set[str] = set()
    for entry in catalog.entries:
        prov = entry.provenance
        if prov.source_url in sources:
            slot = sources[prov.source_url]
            slot["last_verified_at"] = _newest(slot["last_verified_at"], prov.verified_at)
            continue
        sources[prov.source_url] = {
            "id": _unique_id(slugify(prov.authority), used),
            "name": prov.authority,
            "authority": prov.authority,
            "url": prov.source_url,
            "kind": "catalog",
            "last_verified_at": prov.verified_at,
        }
    return sources


def build_status(
    conn,
    catalog: Catalog | None = None,
    *,
    today: date | None = None,
    fresh_after_days: int = FRESH_AFTER_DAYS,
) -> dict[str, Any]:
    """Aggregate every official source into one status payload with alerts."""
    cat = catalog if catalog is not None else load_catalog()
    now = today if today is not None else datetime.now(UTC).date()
    checks = storage.latest_source_checks(conn)
    used: set[str] = set()

    sources: dict[str, dict[str, Any]] = {}
    for url in collector.NHTSA_SGO_URLS:
        stem = url.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        sources[url] = {
            "id": _unique_id(slugify(stem), used),
            "name": COLLECTOR_NAMES.get(url, url),
            "authority": "NHTSA",
            "url": url,
            "kind": "collector",
            "last_verified_at": storage.last_verified_at(conn, url),
        }
    for url, entry in _catalog_sources(cat).items():
        known = sources.get(url)
        if known is None:
            entry["id"] = _unique_id(entry["id"], used)
            sources[url] = entry
        else:
            known["last_verified_at"] = _newest(known["last_verified_at"], entry["last_verified_at"])

    published: list[dict[str, Any]] = []
    alerts: list[dict[str, str]] = []
    for source in sources.values():
        check = checks.get(source["url"])
        change = check["details"].get("document_change") if check else None
        verified = _newest(source["last_verified_at"], check["checked_at"][:10] if check and check["ok"] else None)
        days = None if verified is None else (now - date.fromisoformat(verified[:10])).days
        if change:
            state = "changed"
        elif check is not None and not check["ok"]:
            state = "down"
        elif verified is None:
            state = "unknown"
        elif days is not None and days > fresh_after_days:
            state = "stale"
        else:
            state = "ok"
        if state == "changed":
            detail = (
                f"documento oficial cambiado: evidence_hash {change['previous_evidence_hash']}"
                f" → {change['new_evidence_hash']}"
            )
        elif state == "down":
            detail = f"última comprobación fallida: {check['error'] or 'sin detalle'}"
        elif state == "stale":
            detail = f"{days} días sin verificar (máximo {fresh_after_days})"
        else:
            detail = ""
        published.append(
            {
                **source,
                "last_verified_at": verified,
                "days_since_verified": days,
                "last_check": check,
                "state": state,
            }
        )
        if state == "changed":
            alerts.append(
                {
                    "source": source["id"],
                    "type": "changed",
                    "norm": change["norm"],
                    "detected_at": check["checked_at"],
                    "previous_evidence_hash": change["previous_evidence_hash"],
                    "new_evidence_hash": change["new_evidence_hash"],
                    "previous_verified_at": change.get("previous_verified_at"),
                    "detail": detail,
                }
            )
        elif detail:
            alerts.append({"source": source["id"], "type": state, "detail": detail})

    reports = storage.count_reports(conn)
    if reports:
        from app import web

        _, totals, _ = web._accident_counts(storage.iter_incidents(conn))
        if sum(totals.values()) == 0:
            alerts.append(
                {
                    "source": "accidents",
                    "type": "empty",
                    "detail": f"{reports} informes guardados pero el total de accidentes es cero",
                }
            )

    return {
        "status": "alert" if alerts else "ok",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "fresh_after_days": fresh_after_days,
        "reports_without_same_incident_id": storage.count_reports_without_incident_id(conn),
        "sources": published,
        "alerts": alerts,
    }


def render_status(payload: dict[str, Any], lang: str = "es") -> str:
    """Source status page in Spanish and English (/es/estado/, /en/estado/)."""
    from app import web

    text = TEXT[lang]
    rows = "".join(
        "<tr>"
        f'<th scope="row">{escape(source_label(source, lang))}</th>'
        f"<td>{_time_cell(source['last_verified_at'], lang)}</td>"
        f'<td class="state-{escape(source["state"])}">'
        f"{escape(STATE_LABELS[lang][source['state']])}</td>"
        "</tr>"
        for source in payload["sources"]
    )
    body = (
        f'<p class="lead">{escape(text["overall"])}: '
        f'<strong>{escape(OVERALL_LABELS[lang][payload["status"]])}</strong> · '
        f'{escape(text["updated"])}: '
        f'{_time_cell(payload["generated_at"], lang, with_time=True)}</p>\n'
        '<div class="table-wrap"><table>\n<thead><tr>'
        f'<th scope="col">{escape(text["source"])}</th>'
        f'<th scope="col">{escape(text["last_verification"])}</th>'
        f'<th scope="col">{escape(text["state"])}</th></tr></thead>\n'
        f"<tbody>{rows}</tbody>\n</table></div>"
    )
    return web.render_page(
        title=text["status_title"], body=body, lang=lang, paths=web.page_paths("status")
    )


def render_html(payload: dict[str, Any]) -> str:
    """Server-rendered Spanish status page at /estado, readable without JavaScript."""
    text = TEXT["es"]
    rows = []
    for source in payload["sources"]:
        days = source["days_since_verified"]
        state = source["state"]
        rows.append(
            "<tr>"
            f'<th scope="row">{escape(source_label(source))}</th>'
            f"<td>{escape(authority_label(source['authority']))}</td>"
            f"<td>{escape(source['url'])}</td>"
            f"<td>{_time_cell(source['last_verified_at'])}</td>"
            f'<td class="num">{"—" if days is None else days}</td>'
            f'<td class="state-{escape(state)}">{escape(STATE_LABELS["es"][state])}</td>'
            "</tr>"
        )
    if payload["alerts"]:
        items = "".join(
            f"<li><strong>{escape(alert['source'])}</strong>: {escape(alert['detail'])}</li>"
            for alert in payload["alerts"]
        )
        alerts_html = f"<h2>{escape(text['alerts'])}</h2><ul>{items}</ul>"
    else:
        alerts_html = f"<p>{escape(text['no_alerts'])}</p>"
    body = (
        f'<p class="lead">{escape(text["overall"])}: '
        f'<strong>{escape(OVERALL_LABELS["es"][payload["status"]])}</strong> · '
        f'{escape(text["generated"])}: {_time_cell(payload["generated_at"], with_time=True)} · '
        f'{escape(text["max_freshness"])}: {payload["fresh_after_days"]} {escape(text["days"])}</p>\n'
        f"{alerts_html}\n"
        '<div class="table-wrap"><table>\n<thead><tr>'
        f'<th scope="col">{escape(text["source"])}</th>'
        f'<th scope="col">{escape(text["authority"])}</th>'
        f'<th scope="col">{escape(text["url"])}</th>'
        f'<th scope="col">{escape(text["last_verification"])}</th>'
        f'<th class="num" scope="col">{escape(text["days_column"])}</th>'
        f'<th scope="col">{escape(text["state"])}</th></tr></thead>\n<tbody>\n'
        + "\n".join(rows)
        + "\n</tbody>\n</table></div>"
    )
    return marco.render_marco(
        title=text["status_title"],
        current="",
        body=body,
        lang="es",
        paths={"es": "/estado", "en": marco.PAGES["status"]["en"]},
        heading=text["heading"],
    )
