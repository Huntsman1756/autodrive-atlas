"""Marco común de cabecera, menú y pie para todas las páginas, en español e inglés."""

from __future__ import annotations

from html import escape

STYLESHEET = "/static/estilo.css"
DOWNLOAD_PATH = "/datos/descarga.csv"

# Mismas direcciones que app/web.py PAGES; nunca cambian.
PAGES: dict[str, dict[str, str]] = {
    "home": {"es": "/es/", "en": "/en/"},
    "map": {"es": "/es/mapa/", "en": "/en/map/"},
    "levels": {"es": "/es/niveles/", "en": "/en/levels/"},
    "accidents": {"es": "/es/accidentes/", "en": "/en/accidents/"},
    "liability": {"es": "/es/responsabilidad/", "en": "/en/liability/"},
    "calendar": {"es": "/es/2027/", "en": "/en/2027/"},
    "comparador": {"es": "/es/comparador/", "en": "/en/comparator/"},
    "faq": {"es": "/es/preguntas/", "en": "/en/faq/"},
    "glossary": {"es": "/es/glosario/", "en": "/en/glossary/"},
    "status": {"es": "/es/estado/", "en": "/en/estado/"},
    "legal": {"es": "/es/legal/", "en": "/en/legal/"},
}

TEXT = {
    "es": {
        "nav_label": "Principal",
        "menu_button": "Menú",
        "more": "Más",
        "language": "English",
        "language_code": "en",
        "menu": (
            ("map", "Países"),
            ("levels", "Niveles"),
            ("accidents", "Accidentes"),
            ("liability", "Quién responde"),
            ("calendar", "Calendario"),
        ),
        "more_menu": (
            ("comparador", "Coche, robotaxi o bus"),
            ("faq", "Preguntas frecuentes"),
            ("glossary", "Glosario"),
        ),
        "footer": "AutoDrive Atlas — datos abiertos con fuentes oficiales.",
        "footer_links": (
            ("status", "Estado de las fuentes"),
            (DOWNLOAD_PATH, "Descargar datos"),
        ),
        "easy_read": "Lectura fácil",
        "easy_read_exit": "Salir de lectura fácil",
        "legal": "Aviso legal",
    },
    "en": {
        "nav_label": "Main",
        "menu_button": "Menu",
        "more": "More",
        "language": "Spanish",
        "language_code": "es",
        "menu": (
            ("map", "Countries"),
            ("levels", "Levels"),
            ("accidents", "Accidents"),
            ("liability", "Liability"),
            ("calendar", "Calendar"),
        ),
        "more_menu": (
            ("comparador", "Car, robotaxi or bus"),
            ("faq", "Frequently asked questions"),
            ("glossary", "Glossary"),
        ),
        "footer": "AutoDrive Atlas — open data from official sources.",
        "footer_links": (
            ("status", "Source status"),
            (DOWNLOAD_PATH, "Download data"),
        ),
        "easy_read": "Easy Read",
        "easy_read_exit": "Leave Easy Read",
        "legal": "Legal notice",
    },
}

LOGO = (
    '<svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true">'
    '<path d="M9 2h12l7 26H2z" fill="#4a525c"/>'
    '<path d="M15 5v4M15 13v5M15 22v6" stroke="#ffc629" stroke-width="2.6"/></svg>'
)


def _link(href: str, label: str, current: bool = False) -> str:
    attr = ' aria-current="page"' if current else ""
    return f'<a href="{escape(href)}"{attr}>{escape(label)}</a>'


def _menu_link(key: str, label: str, lang: str, current: str) -> str:
    return _link(PAGES[key][lang], label, current == key)


def _language_link(other_path: str, text: dict[str, str]) -> str:
    code = text["language_code"]
    return (
        f'<a href="{escape(other_path)}" lang="{code}" hreflang="{code}">'
        f'{escape(text["language"])}</a>'
    )


def _header(lang: str, current: str, other_path: str, text: dict[str, str]) -> str:
    main_items = "".join(
        _menu_link(key, label, lang, current) for key, label in text["menu"]
    )
    more_items = "".join(
        f"<li>{_menu_link(key, label, lang, current)}</li>"
        for key, label in text["more_menu"]
    )
    mobile_items = "".join(
        f"<li>{_menu_link(key, label, lang, current)}</li>"
        for key, label in text["menu"] + text["more_menu"]
    )
    return (
        f'<header class="cab"><div class="ancho">\n'
        f'  <a class="marca" href="{escape(PAGES["home"][lang])}">{LOGO}AutoDrive Atlas</a>\n'
        f'  <nav class="menu" aria-label="{escape(text["nav_label"])}">'
        f"{main_items}"
        f'<details class="mas"><summary>{escape(text["more"])}</summary>'
        f"<ul>{more_items}</ul></details>"
        f"{_language_link(other_path, text)}</nav>\n"
        f'  <details class="movil"><summary>{escape(text["menu_button"])}</summary>'
        f"<ul>{mobile_items}"
        f"<li>{_language_link(other_path, text)}</li></ul></details>\n"
        "</div></header>"
    )


def _footer(lang: str, page_path: str, easy_read: bool, text: dict[str, str]) -> str:
    toggle_href = f"{page_path}?lectura-facil={'0' if easy_read else '1'}"
    easy_label = text["easy_read_exit"] if easy_read else text["easy_read"]
    items = "".join(
        f"<li>{_link(PAGES[key][lang] if key in PAGES else key, label)}</li>"
        for key, label in text["footer_links"]
    )
    easy = f"<li>{_link(toggle_href, easy_label)}</li>"
    legal = f"<li>{_link(PAGES['legal'][lang], text['legal'])}</li>"
    return (
        '<footer class="pie"><div class="ancho">\n'
        f"  <ul>{items}{easy}{legal}</ul>\n"
        f'  <p class="nota suave">{escape(text["footer"])}</p>\n'
        "</div></footer>"
    )


def render_marco(
    title: str,
    current: str,
    body: str,
    *,
    lang: str = "es",
    paths: dict[str, str] | None = None,
    easy_read: bool = False,
    extra_head: str = "",
) -> str:
    """Full HTML page with the shared header, menu and footer around `body`."""
    text = TEXT[lang]
    if paths is None:
        paths = PAGES.get(current, PAGES["home"])
    other_lang = "en" if lang == "es" else "es"
    other_path = paths.get(other_lang, PAGES["home"][other_lang])
    page_path = paths.get(lang, PAGES["home"][lang])
    return (
        "<!doctype html>\n"
        f'<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n"
        f'<link rel="stylesheet" href="{STYLESHEET}">\n'
        f"{extra_head}</head>\n<body>\n"
        f"{_header(lang, current, other_path, text)}\n"
        f'<main class="ancho">\n<h1>{escape(title)}</h1>\n{body}\n</main>\n'
        f"{_footer(lang, page_path, easy_read, text)}\n"
        "</body>\n</html>\n"
    )
