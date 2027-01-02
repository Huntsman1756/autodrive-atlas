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

from app import collector, storage
from app.catalog import Catalog, load_catalog

FRESH_AFTER_DAYS = 30
SLUG_RE = re.compile(r"[^a-z0-9]+")
STATE_LABELS = {
    "ok": "correcto",
    "stale": "frescura caducada",
    "down": "fuente caída",
    "changed": "documento oficial cambiado",
    "unknown": "sin verificar",
}
COLLECTOR_NAMES: dict[str, str] = {
    collector.NHTSA_SGO_URLS[0]: "NHTSA SGO — informes de incidentes ADS",
    collector.NHTSA_SGO_URLS[1]: "NHTSA SGO — informes de incidentes ADAS",
}
STYLE = """<style>
body { font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; color: #111; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid #ccc; padding: .4rem .6rem; text-align: left; font-size: .95rem; }
.state-down, .state-stale { color: #a40000; font-weight: 600; }
.state-ok { color: #0a6b0a; }
</style>"""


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


def render_html(payload: dict[str, Any]) -> str:
    """Server-rendered status page, readable without JavaScript."""
    rows = []
    for source in payload["sources"]:
        days = source["days_since_verified"]
        rows.append(
            "<tr>"
            f"<td>{escape(source['name'])}</td>"
            f"<td>{escape(source['authority'])}</td>"
            f"<td>{escape(source['url'])}</td>"
            f"<td>{escape(source['last_verified_at'] or '—')}</td>"
            f"<td>{'—' if days is None else days}</td>"
            f"<td class=\"state-{escape(source['state'])}\">{escape(STATE_LABELS[source['state']])}</td>"
            "</tr>"
        )
    if payload["alerts"]:
        items = "".join(
            f"<li><strong>{escape(alert['source'])}</strong>: {escape(alert['detail'])}</li>"
            for alert in payload["alerts"]
        )
        alerts_html = f"<h2>Alertas</h2><ul>{items}</ul>"
    else:
        alerts_html = "<p>Sin alertas: todas las fuentes están dentro del plazo de frescura.</p>"
    return (
        "<!doctype html>\n"
        '<html lang="es">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>Estado de las fuentes — AutoDrive Atlas</title>\n"
        f"{STYLE}\n</head>\n<body>\n"
        "<h1>Estado de las fuentes</h1>\n"
        f"<p>Estado general: <strong>{escape(payload['status'])}</strong> · "
        f"Generado: {escape(payload['generated_at'])} · "
        f"Frescura máxima: {payload['fresh_after_days']} días</p>\n"
        f"{alerts_html}\n"
        "<table>\n<thead><tr><th>Fuente</th><th>Autoridad</th><th>URL</th>"
        "<th>Última verificación</th><th>Días</th><th>Estado</th></tr></thead>\n<tbody>\n"
        + "\n".join(rows)
        + "\n</tbody>\n</table>\n</body>\n</html>\n"
    )
