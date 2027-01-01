"""Server-rendered Spanish and English pages with fixed URLs."""

from __future__ import annotations

import json
import os
import sqlite3
from html import escape
from typing import Any, Callable

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from app import status
from app.calendar import DEFAULT_CALENDAR_PATH, HitoCalendario, cargar_calendario, rango_fechas
from app.catalog import DEFAULT_CATALOG_PATH, Catalog, load_catalog
from app.comparador import DEFAULT_COMPARADOR_PATH, Comparador, cargar_comparador
from app.map_data import (
    DEFAULT_WORLD_ATLAS_PATH,
    PaisMapa,
    cargar_paises,
    paises_como_csv,
    paises_como_dicts,
)

BASE_URL = os.environ.get("AUTODRIVE_BASE_URL", "https://autodrive.h1756.es").rstrip("/")
TOPOJSON_PATH = "/data/world-atlas-countries-110m.json"

PAGES = (
    {"key": "home", "es": "/es/", "en": "/en/"},
    {"key": "status", "es": "/es/estado/", "en": "/en/estado/"},
    {"key": "calendar", "es": "/es/2027/", "en": "/en/2027/"},
    {"key": "comparador", "es": "/es/comparador/", "en": "/en/comparator/"},
    {"key": "map", "es": "/es/mapa/", "en": "/en/map/"},
)
SITE_URLS = tuple(page[lang] for page in PAGES for lang in ("es", "en"))

TEXT = {
    "es": {
        "home_title": "Reportes y estado del catálogo",
        "status_title": "Estado de las fuentes — AutoDrive Atlas",
        "nav": '<a href="/es/">Inicio</a> · <a href="/es/estado/">Estado</a> · <a href="/es/mapa/">Mapa</a> · <a href="/es/2027/">Calendario 2027</a> · <a href="/es/comparador/">Comparador</a>',
        "comparador_title": "Coche particular vs. Robotaxi vs. Transporte público",
        "map_title": "Mapa del robotaxi y de la conducción autónoma por país",
        "map_iso": "ISO",
        "map_country": "País",
        "map_level": "Nivel",
        "map_robotaxi": "Robotaxi comercial",
        "map_robotaxi_yes": "Sí",
        "map_robotaxi_no": "No",
        "map_legend": "Colores por nivel SAE (L2+, L3, L4); los países con robotaxi comercial llevan contorno oscuro.",
        "comparador_source": "Fuente",
        "unconfirmed": "sin confirmar",
        "calendar_title": "Calendario regulatorio 2027",
        "calendar_status": {"confirmado": "confirmado", "previsto": "previsto"},
        "calendar_source": "Fuente",
        "calendar_date": "Fecha",
        "calendar_event": "Hito",
        "calendar_region": "Región",
        "calendar_estado": "Estado",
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
        "nav": '<a href="/en/">Home</a> · <a href="/en/estado/">Status</a> · <a href="/en/map/">Map</a> · <a href="/en/2027/">2027 calendar</a> · <a href="/en/comparator/">Comparator</a>',
        "comparador_title": "Private car vs. robotaxi vs. public transport",
        "map_title": "Robotaxi and self-driving map by country",
        "map_iso": "ISO",
        "map_country": "Country",
        "map_level": "Level",
        "map_robotaxi": "Commercial robotaxi",
        "map_robotaxi_yes": "Yes",
        "map_robotaxi_no": "No",
        "map_legend": "Colours by SAE level (L2+, L3, L4); countries with a commercial robotaxi carry a dark outline.",
        "comparador_source": "Source",
        "unconfirmed": "unconfirmed",
        "calendar_title": "2027 regulatory calendar",
        "calendar_status": {"confirmado": "confirmed", "previsto": "expected"},
        "calendar_source": "Source",
        "calendar_date": "Date",
        "calendar_event": "Milestone",
        "calendar_region": "Region",
        "calendar_estado": "Status",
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


# Paints the embedded country dataset over the local world-atlas TopoJSON, no external requests.
MAP_JS = (
    """<script>
(function () {
  // ponytail: numeric ISO map for the eight dataset countries; extend when data/map_countries.json grows.
  var NUM = {CN: "156", US: "840", GB: "826", JP: "392", DE: "276", ES: "724", FR: "250", AE: "784"};
  var COLOR = {"L2+": "#0969da", L3: "#9a6700", L4: "#1a7f37"};
  var W = 720, H = 360, SVG = "http://www.w3.org/2000/svg";
  var raw = document.getElementById("map-countries");
  var box = document.getElementById("map-container");
  if (!raw || !box || !window.fetch) return;
  var paises = {};
  JSON.parse(raw.textContent).forEach(function (p) { paises[NUM[p.iso]] = p; });
  function puntos(topo) {
    var s = topo.transform.scale, t = topo.transform.translate;
    return topo.arcs.map(function (arco) {
      var x = 0, y = 0;
      return arco.map(function (d) {
        x += d[0]; y += d[1];
        return [(x * s[0] + t[0] + 180) / 360 * W, (90 - (y * s[1] + t[1])) / 180 * H];
      });
    });
  }
  function anillo(indices, arcos) {
    var pts = [];
    indices.forEach(function (i) {
      var arco = i < 0 ? arcos[~i].slice().reverse() : arcos[i];
      arco.forEach(function (p) { pts.push(p[0].toFixed(1) + "," + p[1].toFixed(1)); });
    });
    return "M" + pts.join("L") + "Z";
  }
  function path(geom, arcos) {
    var poligonos = geom.type === "Polygon" ? [geom.arcs] : geom.arcs;
    return poligonos.map(function (poli) {
      return poli.map(function (a) { return anillo(a, arcos); }).join("");
    }).join("");
  }
  fetch("__TOPOJSON__").then(function (r) { return r.json(); }).then(function (topo) {
    var arcos = puntos(topo), svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    svg.setAttribute("role", "img");
    topo.objects.countries.geometries.forEach(function (g) {
      var pais = paises[g.id];
      var el = document.createElementNS(SVG, "path");
      el.setAttribute("d", path(g, arcos));
      el.setAttribute("fill", pais ? (COLOR[pais.nivel] || "#8250df") : "#e5e5e5");
      el.setAttribute("stroke", pais && pais.robotaxi_comercial ? "#111" : "#fff");
      el.setAttribute("stroke-width", pais && pais.robotaxi_comercial ? "1.2" : "0.3");
      if (pais) el.setAttribute("data-iso", pais.iso);
      svg.appendChild(el);
    });
    box.appendChild(svg);
  });
})();
</script>"""
    .replace("__TOPOJSON__", TOPOJSON_PATH)
)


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
        f"{escape(entry.payload.summary)}"
        + ("" if entry.provenance.verificado else f" <em>{escape(text['unconfirmed'])}</em>")
        + "</li>"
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


def _calendar_events(hitos: tuple[HitoCalendario, ...], lang: str) -> list[dict[str, object]]:
    events = []
    for hito in hitos:
        start, end = rango_fechas(hito)
        events.append(
            {
                "@context": "https://schema.org",
                "@type": "Event",
                "name": hito.titulo if lang == "es" else hito.titulo_en,
                "description": hito.resumen_es if lang == "es" else hito.resumen_en,
                "startDate": start.isoformat(),
                "endDate": end.isoformat(),
                "eventStatus": "https://schema.org/EventScheduled",
                "location": {"@type": "Place", "name": hito.region},
                "url": hito.fuente,
            }
        )
    return events


def render_calendar(hitos: tuple[HitoCalendario, ...], lang: str = "es") -> str:
    text = TEXT[lang]
    rows = "".join(
        "<tr>"
        f"<td>{escape(rango_fechas(hito)[0].isoformat())}"
        + (
            f" – {escape(rango_fechas(hito)[1].isoformat())}"
            if rango_fechas(hito)[0] != rango_fechas(hito)[1]
            else ""
        )
        + "</td>"
        f"<td><strong>{escape(hito.titulo if lang == 'es' else hito.titulo_en)}</strong>: "
        f"{escape(hito.resumen_es if lang == 'es' else hito.resumen_en)}</td>"
        f"<td>{escape(hito.region)}</td>"
        f"<td>{escape(text['calendar_status'][hito.estado])}"
        + ("" if hito.verificado else f" · {escape(text['unconfirmed'])}")
        + "</td>"
        f'<td><a href="{escape(hito.fuente)}">{escape(text["calendar_source"])}</a></td>'
        "</tr>"
        for hito in hitos
    )
    jsonld = json.dumps(_calendar_events(hitos, lang), ensure_ascii=False).replace("</", "<\\/")
    body = (
        f"<table>\n<thead><tr><th>{text['calendar_date']}</th><th>{text['calendar_event']}</th>"
        f"<th>{text['calendar_region']}</th><th>{text['calendar_estado']}</th>"
        f"<th>{text['calendar_source']}</th></tr></thead>\n"
        f"<tbody>{rows}</tbody>\n</table>\n"
        f'<script type="application/ld+json">{jsonld}</script>'
    )
    return render_page(title=text["calendar_title"], body=body, lang=lang, paths=page_paths("calendar"))


def render_comparador(comparador: Comparador, lang: str = "es") -> str:
    text = TEXT[lang]
    headers = "".join(
        f'<th scope="col">{escape(columna.es if lang == "es" else columna.en)}</th>'
        for columna in comparador.columnas
    )
    rows = "".join(
        "<tr>"
        f'<th scope="row">{escape(fila.etiqueta.es if lang == "es" else fila.etiqueta.en)} '
        f'<a href="{escape(fila.fuente)}">{escape(text["comparador_source"])}</a>'
        + ("" if fila.verificado else f" · <em>{escape(text['unconfirmed'])}</em>")
        + "</th>"
        + "".join(
            f"<td>{escape(getattr(fila, columna.id).es if lang == 'es' else getattr(fila, columna.id).en)}</td>"
            for columna in comparador.columnas
        )
        + "</tr>"
        for fila in comparador.filas
    )
    body = (
        "<table>\n"
        f"<thead><tr><td></td>{headers}</tr></thead>\n"
        f"<tbody>{rows}</tbody>\n</table>"
    )
    return render_page(
        title=text["comparador_title"], body=body, lang=lang, paths=page_paths("comparador")
    )


def render_map(paises: tuple[PaisMapa, ...], lang: str = "es") -> str:
    text = TEXT[lang]
    rows = "".join(
        "<tr>"
        f'<td><a href="{escape(pais.fuente_oficial)}">{escape(pais.iso)}</a></td>'
        f"<td>{escape(pais.nombre_es if lang == 'es' else pais.nombre_en)}</td>"
        f"<td>{escape(pais.nivel)}</td>"
        f"<td>{escape(text['map_robotaxi_yes'] if pais.robotaxi_comercial else text['map_robotaxi_no'])}</td>"
        "</tr>"
        for pais in paises
    )
    datos = json.dumps(paises_como_dicts(paises), ensure_ascii=False).replace("</", "<\\/")
    body = (
        '<div id="map-container"></div>\n'
        f"<p>{text['map_legend']}</p>\n"
        f"<table>\n<thead><tr><th>{text['map_iso']}</th><th>{text['map_country']}</th>"
        f"<th>{text['map_level']}</th><th>{text['map_robotaxi']}</th></tr></thead>\n"
        f"<tbody>{rows}</tbody>\n</table>\n"
        f'<script type="application/json" id="map-countries">{datos}</script>\n'
        f"{MAP_JS}"
    )
    return render_page(title=text["map_title"], body=body, lang=lang, paths=page_paths("map"))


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

    calendar_paths = page_paths("calendar")

    @router.get(calendar_paths["es"], response_class=HTMLResponse)
    def calendario() -> HTMLResponse:
        return HTMLResponse(render_calendar(cargar_calendario(DEFAULT_CALENDAR_PATH), lang="es"))

    @router.get(calendar_paths["en"], response_class=HTMLResponse)
    def calendar_en() -> HTMLResponse:
        return HTMLResponse(render_calendar(cargar_calendario(DEFAULT_CALENDAR_PATH), lang="en"))

    comparador_paths = page_paths("comparador")

    @router.get(comparador_paths["es"], response_class=HTMLResponse)
    def comparador_es() -> HTMLResponse:
        return HTMLResponse(render_comparador(cargar_comparador(DEFAULT_COMPARADOR_PATH), lang="es"))

    @router.get(comparador_paths["en"], response_class=HTMLResponse)
    def comparador_en() -> HTMLResponse:
        return HTMLResponse(render_comparador(cargar_comparador(DEFAULT_COMPARADOR_PATH), lang="en"))

    map_paths = page_paths("map")

    @router.get(map_paths["es"], response_class=HTMLResponse)
    def mapa() -> HTMLResponse:
        return HTMLResponse(render_map(cargar_paises(), lang="es"))

    @router.get(map_paths["en"], response_class=HTMLResponse)
    def mapa_en() -> HTMLResponse:
        return HTMLResponse(render_map(cargar_paises(), lang="en"))

    @router.get(TOPOJSON_PATH)
    def world_atlas() -> Response:
        return Response(DEFAULT_WORLD_ATLAS_PATH.read_text(encoding="utf-8"), media_type="application/json")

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
