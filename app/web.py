"""Server-rendered Spanish pages with fixed URLs."""

from __future__ import annotations

import sqlite3
from html import escape
from typing import Any, Callable

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse

from app import status
from app.catalog import DEFAULT_CATALOG_PATH, Catalog, load_catalog

HOME_TITLE = "Reportes y estado del catálogo"
STATUS_TITLE = "Estado de las fuentes — AutoDrive Atlas"
STYLE = """<style>
body { font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; color: #111; }
header, footer { border-bottom: 1px solid #ccc; margin-bottom: 1rem; padding-bottom: .5rem; }
footer { border-top: 1px solid #ccc; border-bottom: 0; margin-top: 1rem; padding-top: .5rem; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid #ccc; padding: .4rem .6rem; text-align: left; font-size: .95rem; }
</style>"""


def render_page(*, title: str, body: str) -> str:
    """Common layout shared by every SSR page."""
    return (
        "<!doctype html>\n"
        '<html lang="es">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n{STYLE}\n</head>\n<body>\n"
        '<header><nav><a href="/es/">Inicio</a> · <a href="/es/estado/">Estado</a></nav></header>\n'
        f"<main>\n<h1>{escape(title)}</h1>\n{body}\n</main>\n"
        "<footer>AutoDrive Atlas — datos abiertos con fuentes oficiales.</footer>\n"
        "</body>\n</html>\n"
    )


def render_home(catalog: Catalog) -> str:
    entries = "".join(
        f'<li id="{escape(entry.payload.id)}"><strong>{escape(entry.payload.instrument)}</strong>: '
        f"{escape(entry.payload.summary)}</li>"
        for entry in catalog.entries
    )
    body = (
        f"<p>Elementos del catálogo: <strong>{len(catalog.entries)}</strong> · "
        f"Versión: {escape(catalog.catalog_version)}</p>\n"
        f"<ul>{entries}</ul>"
    )
    return render_page(title=HOME_TITLE, body=body)


def render_status(payload: dict[str, Any]) -> str:
    rows = "".join(
        "<tr>"
        f"<td>{escape(source['name'])}</td>"
        f"<td>{escape(source['last_verified_at'] or '—')}</td>"
        f"<td>{escape(status.STATE_LABELS[source['state']])}</td>"
        "</tr>"
        for source in payload["sources"]
    )
    body = (
        f"<p>Estado general: <strong>{escape(payload['status'])}</strong> · "
        f"Actualizado: {escape(payload['generated_at'])}</p>\n"
        "<table>\n<thead><tr><th>Fuente</th><th>Última verificación</th><th>Estado</th></tr></thead>\n"
        f"<tbody>{rows}</tbody>\n</table>"
    )
    return render_page(title=STATUS_TITLE, body=body)


def build_router(conn_dependency: Callable[..., Any]) -> APIRouter:
    router = APIRouter()

    @router.get("/es/", response_class=HTMLResponse)
    def home() -> HTMLResponse:
        return HTMLResponse(render_home(load_catalog(DEFAULT_CATALOG_PATH)))

    @router.get("/es/estado/", response_class=HTMLResponse)
    def estado(conn: sqlite3.Connection = Depends(conn_dependency)) -> HTMLResponse:
        return HTMLResponse(render_status(status.build_status(conn)))

    return router
