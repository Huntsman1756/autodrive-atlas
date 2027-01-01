"""Server-rendered Spanish and English pages with fixed URLs."""

from __future__ import annotations

import json
import os
import re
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
    ISO_NUMERICO,
    RESPONSABLE_POR_NIVEL,
    ROBOTAXI_LABEL,
    SVG_ALTO,
    SVG_ANCHO,
    GeometriaSvg,
    PaisMapa,
    atributos_pais,
    cargar_mapa_svg,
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
MONTHS_ES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)
MONTHS_EN = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
REGIONS = ("europe", "asia", "us")
# The NHTSA order only makes companies report crashes: it never allows a car to drive itself.
NOT_A_PERMISSION = frozenset({"us-federal-nhtsa-sgo-2021-01"})
ANSWER_PRIORITY = ("in_force", "pilot", "adopted", "framework")
ANSWER_CHIPS = {"in_force": "ok", "pilot": "warn"}

TEXT = {
    "es": {
        "home_title": "¿Puede conducir solo un coche hoy en mi país?",
        "status_title": "Estado de las fuentes — AutoDrive Atlas",
        "nav": '<a href="/es/">Inicio</a> · <a href="/es/estado/">Estado</a> · <a href="/es/mapa/">Mapa</a> · <a href="/es/2027/">Calendario 2027</a> · <a href="/es/comparador/">Comparador</a>',
        "comparador_title": "Coche particular vs. Robotaxi vs. Transporte público",
        "map_title": "Mapa del robotaxi y de la conducción autónoma por país",
        "map_country": "País",
        "map_level": "Nivel legal",
        "map_robotaxi": "Robotaxi comercial",
        "map_liability": "Responsable legal",
        "map_source": "Fuente oficial",
        "map_caption": "Países del mapa: nivel legal, robotaxi comercial, responsable legal y fuente oficial",
        "map_legend": "Colores por nivel SAE (L2+, L3, L4); los países con robotaxi comercial llevan contorno oscuro. El responsable legal se indica según el nivel SAE.",
        "map_card_hint": "Pulsa un país del mapa o selecciónalo con el teclado (Tab y flechas) para ver su ficha.",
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
        "home_intro": "Depende del país: en unos ya hay normas en vigor, siempre con condiciones, y en otros solo se permite en pruebas. Busca el tuyo en la tabla.",
        "home_answers": {"in_force": "Norma en vigor, con condiciones", "pilot": "Solo en pruebas", "adopted": "Norma aprobada, aún sin aplicar", "framework": "Hay ley, pero ningún coche autorizado", "unconfirmed": "Sin confirmar", "none": "—"},
        "home_countries": {"DE": "Alemania", "UK": "Reino Unido", "ES": "España", "FR": "Francia", "JP": "Japón", "CN": "China", "KR": "Corea del Sur", "SG": "Singapur", "US-CA": "California"},
        "home_levels": (("L3", "El coche conduce solo en algunos tramos, pero tienes que poder retomar el volante."), ("L4", "No hace falta conductor, pero solo en zonas o condiciones concretas."), ("L5", "Conduce solo en cualquier sitio, sin conductor.")),
        "home_levels_title": "Qué significa cada nivel",
        "home_regions": {"europe": "Europa", "asia": "Asia", "us": "EEUU"},
        "home_region": "País",
        "home_answer": "¿Puede conducir solo?",
        "home_level": "Niveles que cubre",
        "home_official_source": "Fuente oficial verificada",
        "home_source": "Fuente oficial",
        "nav_label": "Navegación",
        "home_updated": "actualizado",
        "home_region_empty": "Sin registros en el catálogo.",
        "home_monthly_title": "Cifra del mes",
        "home_monthly_link": "Ver el dato del mes para compartir",
        "monthly_empty": "Sin cifra del mes disponible.",
        "version": "Versión",
        "overall": "Estado general",
        "updated": "Actualizado",
        "source": "Fuente",
        "last_verification": "Última verificación",
        "state": "Estado",
        "states": status.STATE_LABELS,
    },
    "en": {
        "home_title": "Can a car drive itself in my country today?",
        "status_title": "Source status — AutoDrive Atlas",
        "nav": '<a href="/en/">Home</a> · <a href="/en/estado/">Status</a> · <a href="/en/map/">Map</a> · <a href="/en/2027/">2027 calendar</a> · <a href="/en/comparator/">Comparator</a>',
        "comparador_title": "Private car vs. robotaxi vs. public transport",
        "map_title": "Robotaxi and self-driving map by country",
        "map_country": "Country",
        "map_level": "Legal level",
        "map_robotaxi": "Commercial robotaxi",
        "map_liability": "Responsible party",
        "map_source": "Official source",
        "map_caption": "Map countries: legal level, commercial robotaxi, responsible party and official source",
        "map_legend": "Colours by SAE level (L2+, L3, L4); countries with a commercial robotaxi carry a dark outline. The responsible party is shown by SAE level.",
        "map_card_hint": "Select a country on the map, or focus it with the keyboard (Tab and arrow keys), to see its details.",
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
        "home_intro": "It depends on the country: some already have rules in force, always with conditions, and others only allow trials. Find yours in the table.",
        "home_answers": {"in_force": "Rules in force, with conditions", "pilot": "Trials only", "adopted": "Adopted, not yet applied", "framework": "There is a law, but no authorised car", "unconfirmed": "Unconfirmed", "none": "—"},
        "home_countries": {"DE": "Germany", "UK": "United Kingdom", "ES": "Spain", "FR": "France", "JP": "Japan", "CN": "China", "KR": "South Korea", "SG": "Singapore", "US-CA": "California"},
        "home_levels": (("L3", "The car drives itself on some stretches, but you must be able to take the wheel back."), ("L4", "No driver needed, but only in specific areas or conditions."), ("L5", "Drives itself anywhere, with no driver.")),
        "home_levels_title": "What each level means",
        "home_regions": {"europe": "Europe", "asia": "Asia", "us": "US"},
        "home_region": "Country",
        "home_answer": "Can it drive on its own?",
        "home_level": "Levels covered",
        "home_official_source": "Verified official source",
        "home_source": "Official source",
        "nav_label": "Navigation",
        "home_updated": "updated",
        "home_region_empty": "No catalog records yet.",
        "home_monthly_title": "Monthly figure",
        "home_monthly_link": "See the shareable monthly figure",
        "monthly_empty": "No monthly figure available.",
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

HOME_STYLE = """<style>
:root {
  color-scheme: light;
  --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI Variable Text", "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-mono: ui-monospace, "Cascadia Mono", "SF Mono", Menlo, Consolas, "Liberation Mono", monospace;
  --bg: #f5f6f8; --surface: #ffffff; --surface-2: #f1f3f6; --surface-3: #e8ebf0;
  --border: #dde2e8; --border-strong: #c3cbd5;
  --text: #0f1720; --text-2: #435061; --text-3: #5f6b7a;
  --accent: #1f5fbf; --accent-hover: #1a51a2; --accent-soft: #edf2fa; --accent-deco: #2a78d6;
  --accent-text: #ffffff;
  --ok: #11703f; --ok-bg: #e5f4eb;
  --warn: #855400; --warn-bg: #fcf1d7;
  --bad: #b42318; --bad-bg: #fdeceb;
  --neutral: #4b5665; --neutral-bg: #eceff3;
  --focus: var(--accent);
  --cat-1: #2563eb; --cat-2: #ea580c; --cat-3: #059669;
  --radius-sm: 6px; --gutter: clamp(16px, 3vw, 32px);
  --space-1: 4px; --space-2: 8px; --space-3: 12px; --space-4: 16px; --space-5: 24px; --space-6: 32px;
  --fs-xs: 12px; --fs-sm: 12.5px; --fs-table: 13px; --fs-base: 15px; --fs-h2: 18px;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    color-scheme: dark;
    --bg: #0c1016; --surface: #131a22; --surface-2: #19212b; --surface-3: #212b37;
    --border: #273240; --border-strong: #384656;
    --text: #e7edf3; --text-2: #aab6c3; --text-3: #8b98a7;
    --accent: #5b9cf0; --accent-hover: #74abf2; --accent-soft: rgba(91,156,240,.14);
    --accent-text: #0b1420;
    --ok: #57c98f; --ok-bg: rgba(87,201,143,.13);
    --warn: #e3b448; --warn-bg: rgba(227,180,72,.13);
    --bad: #f47b72; --bad-bg: rgba(244,123,114,.13);
    --neutral: #aab6c3; --neutral-bg: rgba(170,182,195,.12);
    --cat-1: #60a5fa; --cat-2: #fb923c; --cat-3: #34d399;
  }
}
* { box-sizing: border-box; }
.sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
body { font: var(--fs-base)/1.6 var(--font-sans); margin: 0 auto; max-width: 1200px; padding: 24px var(--gutter) 48px; background: var(--bg); color: var(--text); }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }
header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-2); border-bottom: 1px solid var(--border); padding-bottom: var(--space-3); margin-bottom: var(--space-5); }
nav { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-1); }
nav a { padding: 7px 10px; color: var(--text-2); border-radius: var(--radius-sm); font-weight: 500; }
nav a:hover { background: var(--surface-2); text-decoration: none; }
nav a[aria-current="page"], nav a[aria-current="true"] { background: var(--surface-3); color: var(--text); }
.lang-switch { border: 1px solid var(--border); border-radius: var(--radius-sm); padding: 2px; }
h1 { font-size: clamp(22px, 1.4vw + 16px, 30px); line-height: 1.2; letter-spacing: -0.02em; text-wrap: balance; margin: 0 0 var(--space-3); }
h2 { font-size: var(--fs-h2); line-height: 1.3; margin: var(--space-6) 0 var(--space-3); }
p { margin: 0 0 var(--space-3); }
.lead { color: var(--text-2); max-width: 68ch; }
.table-wrap { overflow-x: auto; max-width: 100%; margin: var(--space-4) 0 var(--space-5); }
.world-map { display: block; width: 100%; height: auto; }
.map-table { max-width: none; }
table { width: 100%; max-width: 760px; border-collapse: collapse; font-size: var(--fs-table); }
th, td { padding: 9px 14px; border: 0; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }
th { background: var(--surface-2); color: var(--text-2); font-size: var(--fs-xs); font-weight: 600; white-space: nowrap; }
tbody tr:hover td { background: var(--surface-2); }
.chip { display: inline-flex; align-items: center; gap: 6px; padding: 2px 8px; border-radius: 999px; font-size: var(--fs-xs); font-weight: 500; line-height: 18px; color: var(--neutral); background: var(--neutral-bg); white-space: nowrap; }
.chip::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.chip.ok { color: var(--ok); background: var(--ok-bg); }
.chip.warn { color: var(--warn); background: var(--warn-bg); }
.chip.warn::before { border-radius: 1px; transform: rotate(45deg); }
.chip.bad { color: var(--bad); background: var(--bad-bg); }
.chip.bad::before { border-radius: 1px; }
.chip.neutral { background: transparent; border: 1.5px solid currentColor; }
.chip.neutral::before { display: none; }
section.region { border-top: 1px solid var(--border); padding-top: var(--space-4); }
section.region h2 { margin-top: 0; display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.answers .group th { background: transparent; color: var(--text); font-size: var(--fs-base); padding-top: var(--space-5); }
.answers tbody th { background: transparent; color: var(--text); font-size: var(--fs-table); }
.levels { display: grid; grid-template-columns: max-content 1fr; gap: var(--space-2) var(--space-4); margin: 0 0 var(--space-6); max-width: 68ch; }
.levels dt { font-weight: 600; }
.levels dd { margin: 0; color: var(--text-2); }
.entries { list-style: none; padding: 0; margin: 0; }
.entries li { padding: var(--space-3) 0; border-bottom: 1px solid var(--border); }
.entries li:last-child { border-bottom: 0; }
.fresh { display: block; margin-top: var(--space-1); color: var(--text-3); font-size: var(--fs-sm); }
a.fresh { text-decoration: underline; text-underline-offset: 2px; }
.fresh strong { color: var(--text-2); }
.monthly { border-top: 1px solid var(--border); margin-top: var(--space-6); padding-top: var(--space-4); }
footer { border-top: 1px solid var(--border); color: var(--text-3); font-size: var(--fs-xs); margin-top: var(--space-6); padding: 14px var(--gutter); }
@media (pointer: coarse) { nav a { min-height: 44px; min-width: 44px; display: inline-flex; align-items: center; justify-content: center; } }
@media (max-width: 760px) { body { padding-top: 16px; } th, td { padding: 8px 10px; } .answers .chip { white-space: normal; border-radius: var(--radius-sm); } }
@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }
@media print { header, footer, .lang-switch { display: none; } body { color: #000; background: #fff; } }
</style>"""

MAP_STYLE = """<style>
.world-map path[data-country] { cursor: pointer; }
.world-map path[data-country]:focus { outline: 2px solid var(--focus); outline-offset: 2px; }
.map-card { background: var(--surface); border: 1px solid var(--border-strong); border-radius: var(--radius-sm); margin: var(--space-4) 0; padding: var(--space-3) var(--space-4); }
.map-card p { margin: 0; color: var(--text-3); font-size: var(--fs-sm); }
.map-card strong { display: block; font-size: var(--fs-h2); }
.map-card dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: var(--space-1) var(--space-4); margin: var(--space-2) 0 0; font-size: var(--fs-table); }
.map-card dt { color: var(--text-3); font-weight: 600; }
.map-card dd { margin: 0; }
</style>"""

# Vanilla JS, no dependencies: it only reads the data-* attributes already in the SVG.
MAP_SCRIPT = """<script>
(function () {
  var card = document.getElementById("map-card");
  if (!card) return;
  var paises = document.querySelectorAll(".world-map path[data-country]");
  if (!paises.length) return;
  var sinMovimiento = window.matchMedia("(prefers-reduced-motion: reduce)");
  function etiqueta(campo) { return card.getAttribute("data-label-" + campo) || ""; }
  function fila(dl, campo, valor) {
    var dt = document.createElement("dt");
    dt.textContent = etiqueta(campo);
    var dd = document.createElement("dd");
    dd.textContent = valor;
    dl.appendChild(dt);
    dl.appendChild(dd);
  }
  function mostrar(path) {
    var datos = path.dataset;
    var dl = document.createElement("dl");
    fila(dl, "nivel", datos.nivel);
    fila(dl, "robotaxis", datos.robotaxis);
    fila(dl, "responsable", datos.responsable);
    var dt = document.createElement("dt");
    dt.textContent = etiqueta("fuente");
    var dd = document.createElement("dd");
    var enlace = document.createElement("a");
    enlace.setAttribute("href", datos.fuente);
    enlace.textContent = datos.fuente.split("/")[2] || datos.fuente;
    dd.appendChild(enlace);
    dl.appendChild(dt);
    dl.appendChild(dd);
    var nombre = document.createElement("strong");
    nombre.textContent = datos.country;
    card.textContent = "";
    card.appendChild(nombre);
    card.appendChild(dl);
    card.scrollIntoView({ block: "nearest", behavior: sinMovimiento.matches ? "auto" : "smooth" });
  }
  Array.prototype.forEach.call(paises, function (path, indice) {
    path.addEventListener("click", function () { mostrar(path); });
    path.addEventListener("keydown", function (evento) {
      var tecla = evento.key;
      if (tecla === "Enter" || tecla === " " || tecla === "Spacebar") {
        evento.preventDefault();
        mostrar(path);
      } else if (tecla === "ArrowRight" || tecla === "ArrowDown") {
        evento.preventDefault();
        paises[(indice + 1) % paises.length].focus();
      } else if (tecla === "ArrowLeft" || tecla === "ArrowUp") {
        evento.preventDefault();
        paises[(indice + paises.length - 1) % paises.length].focus();
      }
    });
  });
})();
</script>"""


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


def render_page(
    *, title: str, body: str, lang: str = "es", paths: dict[str, str] | None = None, extra_style: str = ""
) -> str:
    """Common layout shared by every SSR page in both languages."""
    text = TEXT[lang]
    if paths is None:
        paths = page_paths("home")
    es_current = ' aria-current="page"' if lang == "es" else ""
    en_current = ' aria-current="page"' if lang == "en" else ""
    lang_switch = (
        '<nav class="lang-switch" aria-label="Idioma / Language">'
        f'<a href="{escape(paths["es"])}" hreflang="es" lang="es"{es_current}>ES</a>'
        f'<a href="{escape(paths["en"])}" hreflang="en" lang="en"{en_current}>EN</a></nav>'
    )
    return (
        "<!doctype html>\n"
        f'<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n{STYLE}{extra_style}\n{hreflang_links(paths)}</head>\n<body>\n"
        f"<header><nav aria-label=\"{text['nav_label']}\">{text['nav']}</nav>{lang_switch}</header>\n"
        f"<main>\n<h1>{escape(title)}</h1>\n{body}\n</main>\n"
        f"<footer>{text['footer']}</footer>\n"
        "</body>\n</html>\n"
    )


def _country_answer(entries: tuple[Any, ...]) -> str:
    """Strongest status a country has; an unverified record never counts as an answer."""
    if not entries:
        return "none"
    statuses = {entry.payload.status for entry in entries if entry.provenance.verificado}
    return next((status for status in ANSWER_PRIORITY if status in statuses), "unconfirmed")


def _chip(answer: str, text: dict[str, Any]) -> str:
    return (
        f'<span class="chip {ANSWER_CHIPS.get(answer, "neutral")}">'
        f"{escape(text['home_answers'][answer])}</span>"
    )


def _region_rows(entries: tuple[Any, ...], region: str, text: dict[str, Any]) -> str:
    """One row per country; the region keeps a neutral row when it has no country records."""
    rows = []
    for code, name in text["home_countries"].items():
        own = tuple(
            e for e in entries if e.payload.jurisdiction == code and e.payload.id not in NOT_A_PERMISSION
        )
        if not own:
            continue
        levels = ", ".join(sorted({level for e in own for level in e.payload.sae_levels}))
        rows.append(
            f'<tr><th scope="row">{escape(name)}</th><td>{_chip(_country_answer(own), text)}</td>'
            f"<td>{escape(levels)}</td></tr>"
        )
    region_label = escape(text["home_regions"][region])
    if not rows:
        rows.append(f'<tr><th scope="row">{region_label}</th><td>{_chip("none", text)}</td><td>—</td></tr>')
    return (
        f'<tbody><tr class="group"><th scope="rowgroup" colspan="3">{region_label}</th></tr>'
        f'{"".join(rows)}</tbody>'
    )


def _iso_date(value: str | None) -> str:
    if not value:
        return "—"
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value)
    return f"{match.group(3)}/{match.group(2)}/{match.group(1)}" if match else value


def _monthly_sentence(monthly: dict[str, Any] | None, lang: str, text: dict[str, Any]) -> str:
    if not monthly:
        return text["monthly_empty"]
    if monthly.get("texto"):
        return str(monthly["texto"])
    mes = str(monthly.get("mes", ""))
    count = monthly.get("cifras", {}).get("incidentes")
    match = re.fullmatch(r"(\d{4})-(\d{2})", mes)
    if not match or not isinstance(count, int) or not 1 <= int(match.group(2)) <= 12:
        return text["monthly_empty"]
    year, month = int(match.group(1)), int(match.group(2))
    if lang == "es":
        noun = "incidente" if count == 1 else "incidentes"
        return (
            f"En {MONTHS_ES[month - 1]} de {year}, la NHTSA registró {count} {noun} "
            "de conducción autónoma en sus informes SGO."
        )
    noun = "incident" if count == 1 else "incidents"
    return (
        f"In {MONTHS_EN[month - 1]} {year}, NHTSA recorded {count} {noun} "
        "in its SGO crash reports."
    )


def render_home(
    catalog: Catalog, lang: str = "es", monthly: dict[str, Any] | None = None
) -> str:
    text = TEXT[lang]
    groups = []
    sections = []
    for region in REGIONS:
        entries = tuple(entry for entry in catalog.entries if entry.payload.region == region)
        groups.append(_region_rows(entries, region, text))
        items = "".join(
            f'<li id="{escape(entry.payload.id)}"><strong>{escape(entry.payload.instrument)}</strong>: '
            f"{escape((lang == 'es' and entry.payload.summary_es) or entry.payload.summary)}"
            + ("" if entry.provenance.verificado else f" <em>{escape(text['unconfirmed'])}</em>")
            + f'<a class="fresh" href="{escape(entry.provenance.source_url)}">'
            + escape(text["home_official_source" if entry.provenance.verificado else "home_source"])
            + f": <strong>{escape(entry.provenance.authority)}</strong>"
            f" · {escape(text['home_updated'])} "
            f'<time datetime="{escape(entry.provenance.verified_at)}">'
            f"{escape(_iso_date(entry.provenance.verified_at))}</time></a></li>"
            for entry in entries
        )
        if not entries:
            items = f'<li><span class="fresh">{escape(text["home_region_empty"])}</span></li>'
        sections.append(
            f'<section class="region" aria-labelledby="region-{region}">'
            f'<h2 id="region-{region}">{escape(text["home_regions"][region])}</h2>'
            f'<ul class="entries">{items}</ul></section>'
        )
    levels = "".join(
        f"<dt>{level}</dt><dd>{escape(meaning)}</dd>" for level, meaning in text["home_levels"]
    )
    table = (
        '<div class="table-wrap"><table class="answers">'
        f'<caption class="sr-only">{escape(text["home_title"])}</caption>'
        f'<thead><tr><th scope="col">{escape(text["home_region"])}</th>'
        f'<th scope="col">{escape(text["home_answer"])}</th>'
        f'<th scope="col">{escape(text["home_level"])}</th></tr></thead>'
        f'{"".join(groups)}</table></div>'
        f'<h2>{escape(text["home_levels_title"])}</h2><dl class="levels">{levels}</dl>'
    )
    sentence = _monthly_sentence(monthly, lang, text)
    monthly_html = (
        '<section class="monthly" aria-labelledby="monthly-title">'
        f'<h2 id="monthly-title">{escape(text["home_monthly_title"])}</h2>'
        f"<p>{escape(sentence)}</p>"
        f'<p><a href="/compartir/">{escape(text["home_monthly_link"])}</a></p></section>'
    )
    body = (
        f'<p class="lead">{escape(text["home_intro"])}</p>\n'
        f"{table}\n"
        f'<p>{escape(text["entries"])}: <strong>{len(catalog.entries)}</strong> · '
        f'{escape(text["version"])}: {escape(catalog.catalog_version)}</p>\n'
        f'{"".join(sections)}\n'
        f"{monthly_html}"
    )
    return render_page(
        title=text["home_title"],
        body=body,
        lang=lang,
        paths=page_paths("home"),
        extra_style=HOME_STYLE,
    )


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


def render_map(
    paises: tuple[PaisMapa, ...],
    lang: str = "es",
    geometrias: tuple[GeometriaSvg, ...] | None = None,
) -> str:
    text = TEXT[lang]
    if geometrias is None:
        geometrias = cargar_mapa_svg()
    por_numero = {ISO_NUMERICO[pais.iso]: pais for pais in paises if pais.iso in ISO_NUMERICO}
    color_nivel = {"L2+": "var(--cat-1)", "L3": "var(--cat-2)", "L4": "var(--cat-3)"}
    paths = []
    for geometria in geometrias:
        pais = por_numero.get(geometria.id)
        nombre = (pais.nombre_es if lang == "es" else pais.nombre_en) if pais else geometria.nombre
        relleno = color_nivel.get(pais.nivel, "var(--surface-3)") if pais else "var(--surface-3)"
        contorno = "var(--text)" if pais and pais.robotaxi_comercial else "var(--border)"
        ancho = "1.2" if pais and pais.robotaxi_comercial else "0.3"
        data_iso = f' data-iso="{escape(pais.iso)}"' if pais else ""
        atributos = ""
        if pais:
            atributos = "".join(
                f' {campo}="{escape(valor)}"' for campo, valor in atributos_pais(pais, lang).items()
            ) + ' role="button" tabindex="0"'
        paths.append(
            f'<path{data_iso}{atributos} d="{geometria.path}" fill="{relleno}" stroke="{contorno}"'
            f' stroke-width="{ancho}" aria-label="{escape(nombre)}"><title>{escape(nombre)}</title></path>'
        )
    svg = (
        f'<svg class="world-map" viewBox="0 0 {SVG_ANCHO} {SVG_ALTO}" role="group"'
        f' aria-label="{escape(text["map_title"])}">'
        f'<title>{escape(text["map_title"])}</title>{"".join(paths)}</svg>'
    )
    card = (
        '<div class="map-card" id="map-card" role="status" aria-live="polite"'
        f' data-label-nivel="{escape(text["map_level"])}"'
        f' data-label-robotaxis="{escape(text["map_robotaxi"])}"'
        f' data-label-responsable="{escape(text["map_liability"])}"'
        f' data-label-fuente="{escape(text["map_source"])}">'
        f"<p>{escape(text['map_card_hint'])}</p></div>"
    )
    rows = "".join(
        "<tr>"
        f'<th scope="row">{escape(pais.nombre_es if lang == "es" else pais.nombre_en)}</th>'
        f"<td>{escape(pais.nivel)}</td>"
        f"<td>{escape(ROBOTAXI_LABEL[lang][pais.robotaxi_comercial])}</td>"
        f"<td>{escape(RESPONSABLE_POR_NIVEL[lang][pais.nivel])}</td>"
        f'<td><a href="{escape(pais.fuente_oficial)}">{escape(text["map_source"])}</a></td>'
        "</tr>"
        for pais in paises
    )
    tabla = (
        '<div class="table-wrap"><table class="map-table">'
        f'<caption class="sr-only">{escape(text["map_caption"])}</caption>'
        f'<thead><tr><th scope="col">{escape(text["map_country"])}</th>'
        f'<th scope="col">{escape(text["map_level"])}</th>'
        f'<th scope="col">{escape(text["map_robotaxi"])}</th>'
        f'<th scope="col">{escape(text["map_liability"])}</th>'
        f'<th scope="col">{escape(text["map_source"])}</th></tr></thead>'
        f"<tbody>{rows}</tbody></table></div>"
    )
    datos = json.dumps(paises_como_dicts(paises), ensure_ascii=False).replace("</", "<\\/")
    body = (
        f"{svg}\n"
        f"{card}\n"
        f"<p>{escape(text['map_legend'])}</p>\n"
        f"{tabla}\n"
        f'<script type="application/json" id="map-countries">{datos}</script>\n'
        f"{MAP_SCRIPT}"
    )
    return render_page(
        title=text["map_title"],
        body=body,
        lang=lang,
        paths=page_paths("map"),
        extra_style=HOME_STYLE + MAP_STYLE,
    )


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
    def home(conn: sqlite3.Connection = Depends(conn_dependency)) -> HTMLResponse:
        from app import share, storage

        monthly = share.build_share(storage.list_records(conn), base_url=BASE_URL)
        return HTMLResponse(render_home(load_catalog(DEFAULT_CATALOG_PATH), lang="es", monthly=monthly))

    @router.get(home_paths["en"], response_class=HTMLResponse)
    def home_en(conn: sqlite3.Connection = Depends(conn_dependency)) -> HTMLResponse:
        from app import share, storage

        monthly = share.monthly_figure(storage.list_records(conn))
        return HTMLResponse(render_home(load_catalog(DEFAULT_CATALOG_PATH), lang="en", monthly=monthly))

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
