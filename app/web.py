"""Server-rendered Spanish and English pages with fixed URLs."""

from __future__ import annotations

import os
import sqlite3
from html import escape
from typing import Any, Callable

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from app import status
from app.catalog import DEFAULT_CATALOG_PATH, Catalog, load_catalog
from app.map_data import cargar_paises, paises_como_csv, paises_como_dicts

BASE_URL = os.environ.get("AUTODRIVE_BASE_URL", "https://autodrive.h1756.es").rstrip("/")

PAGES = (
    {"key": "home", "es": "/es/", "en": "/en/"},
    {"key": "status", "es": "/es/estado/", "en": "/en/estado/"},
)
SITE_URLS = tuple(page[lang] for page in PAGES for lang in ("es", "en"))

TEXT = {
    "es": {
        "home_title": "Reportes y estado del catálogo",
        "status_title": "Estado de las fuentes — AutoDrive Atlas",
        "nav": '<a href="/es/">Inicio</a> · <a href="/es/estado/">Estado</a>',
        "footer": "AutoDrive Atlas — datos abiertos con fuentes oficiales.",
        "entries": "Elementos del catálogo",
        "version": "Versión",
        "overall": "Estado general",
        "updated": "Actualizado",
        "source": "Fuente",
        "last_verification": "Última verificación",
        "state": "Estado",
        "states": status.STATE_LABELS,
    },
    "en": {
        "home_title": "Reports and catalog status",
        "status_title": "Source status — AutoDrive Atlas",
        "nav": '<a href="/en/">Home</a> · <a href="/en/estado/">Status</a>',
        "footer": "AutoDrive Atlas — open data from official sources.",
        "entries": "Catalog entries",
        "version": "Version",
        "overall": "Overall status",
        "updated": "Updated",
        "source": "Source",
        "last_verification": "Last verification",
        "state": "State",
        "states": {
            "ok": "ok",
            "stale": "stale freshness",
            "down": "source down",
            "unknown": "unchecked",
        },
    },
}
STYLE = """<style>
body { font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; color: #111; }
header, footer { border-bottom: 1px solid #ccc; margin-bottom: 1rem; padding-bottom: .5rem; }
footer { border-top: 1px solid #ccc; border-bottom: 0; margin-top: 1rem; padding-top: .5rem; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid #ccc; padding: .4rem .6rem; text-align: left; font-size: .95rem; }
</style>"""


def page_paths(key: str) -> dict[str, str]:
    for page in PAGES:
        if page["key"] == key:
            return page
    raise KeyError(key)


def absolute_url(path: str) -> str:
    return f"{BASE_URL}{path}"


def hreflang_links(paths: dict[str, str]) -> str:
    return (
        f'<link rel="alternate" hreflang="es" href="{escape(absolute_url(paths["es"]))}">\n'
        f'<link rel="alternate" hreflang="en" href="{escape(absolute_url(paths["en"]))}">\n'
    )


def render_page(*, title: str, body: str, lang: str = "es", paths: dict[str, str] | None = None) -> str:
    """Common layout shared by every SSR page in both languages."""
    text = TEXT[lang]
    if paths is None:
        paths = page_paths("home")
    return (
        "<!doctype html>\n"
        f'<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n{STYLE}\n{hreflang_links(paths)}</head>\n<body>\n"
        f"<header><nav>{text['nav']}</nav></header>\n"
        f"<main>\n<h1>{escape(title)}</h1>\n{body}\n</main>\n"
        f"<footer>{text['footer']}</footer>\n"
        "</body>\n</html>\n"
    )


def render_home(catalog: Catalog, lang: str = "es") -> str:
    text = TEXT[lang]
    entries = "".join(
        f'<li id="{escape(entry.payload.id)}"><strong>{escape(entry.payload.instrument)}</strong>: '
        f"{escape(entry.payload.summary)}</li>"
        for entry in catalog.entries
    )
    body = (
        f"<p>{text['entries']}: <strong>{len(catalog.entries)}</strong> · "
        f"{text['version']}: {escape(catalog.catalog_version)}</p>\n"
        f"<ul>{entries}</ul>"
    )
    return render_page(title=text["home_title"], body=body, lang=lang, paths=page_paths("home"))


def render_status(payload: dict[str, Any], lang: str = "es") -> str:
    text = TEXT[lang]
    rows = "".join(
        "<tr>"
        f"<td>{escape(source['name'])}</td>"
        f"<td>{escape(source['last_verified_at'] or '—')}</td>"
        f"<td>{escape(text['states'][source['state']])}</td>"
        "</tr>"
        for source in payload["sources"]
    )
    body = (
        f"<p>{text['overall']}: <strong>{escape(payload['status'])}</strong> · "
        f"{text['updated']}: {escape(payload['generated_at'])}</p>\n"
        f"<table>\n<thead><tr><th>{text['source']}</th><th>{text['last_verification']}</th>"
        f"<th>{text['state']}</th></tr></thead>\n"
        f"<tbody>{rows}</tbody>\n</table>"
    )
    return render_page(title=text["status_title"], body=body, lang=lang, paths=page_paths("status"))


def render_sitemap() -> str:
    urls = "".join(f"  <url><loc>{escape(absolute_url(path))}</loc></url>\n" for path in SITE_URLS)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}</urlset>\n"
    )


def render_llms() -> str:
    lines = [
        "# AutoDrive Atlas",
        "",
        "Observatory of autonomous driving regulation, safety data and source status "
        "(available in Spanish and English).",
        "",
        "## Pages",
        "",
    ]
    lines.extend(f"- {absolute_url(path)}" for path in SITE_URLS)
    return "\n".join(lines) + "\n"


def build_router(conn_dependency: Callable[..., Any]) -> APIRouter:
    router = APIRouter()
    home_paths = page_paths("home")
    status_paths = page_paths("status")

    @router.get(home_paths["es"], response_class=HTMLResponse)
    def home() -> HTMLResponse:
        return HTMLResponse(render_home(load_catalog(DEFAULT_CATALOG_PATH), lang="es"))

    @router.get(home_paths["en"], response_class=HTMLResponse)
    def home_en() -> HTMLResponse:
        return HTMLResponse(render_home(load_catalog(DEFAULT_CATALOG_PATH), lang="en"))

    @router.get(status_paths["es"], response_class=HTMLResponse)
    def estado(conn: sqlite3.Connection = Depends(conn_dependency)) -> HTMLResponse:
        return HTMLResponse(render_status(status.build_status(conn), lang="es"))

    @router.get(status_paths["en"], response_class=HTMLResponse)
    def estado_en(conn: sqlite3.Connection = Depends(conn_dependency)) -> HTMLResponse:
        return HTMLResponse(render_status(status.build_status(conn), lang="en"))

    @router.get("/sitemap.xml")
    def sitemap() -> Response:
        return Response(render_sitemap(), media_type="application/xml")

    @router.get("/llms.txt", response_class=PlainTextResponse)
    def llms() -> PlainTextResponse:
        return PlainTextResponse(render_llms())

    @router.get("/data/paises.json")
    def paises_json() -> list[dict[str, object]]:
        return paises_como_dicts(cargar_paises())

    @router.get("/data/paises.csv")
    def paises_csv() -> Response:
        return Response(paises_como_csv(cargar_paises()), media_type="text/csv; charset=utf-8")

    return router
