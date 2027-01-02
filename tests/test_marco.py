"""Marco común: cabecera, menú, pie y estilo (issue #97)."""

import re
import unittest
from pathlib import Path

from app import marco, web

ROOT = Path(__file__).resolve().parent.parent
CSS = ROOT / "app" / "static" / "estilo.css"
MAQUETA = ROOT / "docs" / "maqueta" / "portada.html"
MAPA = ROOT / "docs" / "autopilot" / "mapa.md"

MENU_ES = {
    "Países": "/es/mapa/",
    "Niveles": "/es/niveles/",
    "Accidentes": "/es/accidentes/",
    "Quién responde": "/es/responsabilidad/",
    "Calendario": "/es/2027/",
    "Coche, robotaxi o bus": "/es/comparador/",
    "Preguntas frecuentes": "/es/preguntas/",
    "Glosario": "/es/glosario/",
}
MENU_EN = {
    "Countries": "/en/map/",
    "Levels": "/en/levels/",
    "Accidents": "/en/accidents/",
    "Liability": "/en/liability/",
    "Calendar": "/en/2027/",
    "Car, robotaxi or bus": "/en/comparator/",
    "Frequently asked questions": "/en/faq/",
    "Glossary": "/en/glossary/",
}
FOOTER_ES = {"Estado de las fuentes": "/es/estado/", "Descargar datos": "/datos/descarga.csv"}
FOOTER_EN = {"Source status": "/en/estado/", "Download data": "/datos/descarga.csv"}
EN_WORDS = (
    "Countries", "Levels", "Accidents", "Liability", "Calendar", "More",
    "Frequently asked questions", "Glossary", "Spanish", "Easy Read",
    "Download data", "Legal notice", "Source status",
)
ES_WORDS = (
    "Países", "Niveles", "Accidentes", "Quién responde", "Calendario", "Más",
    "Preguntas frecuentes", "Glosario", "English", "Lectura fácil",
    "Descargar datos", "Aviso legal", "Estado de las fuentes", "Menú",
)


def visible_text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def whole_word(word, text):
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text)


def render(lang="es", current="map", easy_read=False, paths=None):
    return marco.render_marco(
        "Título de prueba",
        current,
        '<p class="suave">Contenido</p>',
        lang=lang,
        easy_read=easy_read,
        paths=paths,
    )


class MarcoMenuTest(unittest.TestCase):
    def test_menu_es_completo(self):
        html = render("es")
        for label, href in MENU_ES.items():
            self.assertIn(f'href="{href}"', html, href)
        # Cada etiqueta sale en el menú de escritorio y en el de móvil.
        for label in MENU_ES:
            self.assertIn(f">{label}</a>", html, label)
        self.assertIn(">Más</summary>", html)
        self.assertGreaterEqual(html.count(">Países</a>"), 2)

    def test_menu_en_completo(self):
        html = render("en")
        for label, href in MENU_EN.items():
            self.assertIn(f'href="{href}"', html, href)
        for label in MENU_EN:
            self.assertIn(f">{label}</a>", html, label)
        self.assertIn(">More</summary>", html)
        self.assertGreaterEqual(html.count(">Countries</a>"), 2)

    def test_menu_hrefs_are_real_pages(self):
        known = set(web.SITE_URLS) | {"/datos/descarga.csv"}
        mapa = MAPA.read_text(encoding="utf-8")
        for lang in ("es", "en"):
            for href in re.findall(r'href="(/[^"]*)"', render(lang)):
                if href.startswith("/static/") or "lectura-facil" in href:
                    continue
                if href.startswith(f"/{lang}/legal/"):
                    self.assertIn(href, mapa)
                    continue
                self.assertIn(href, known)

    def test_aria_current_marks_current_page(self):
        html = render("es", current="accidents")
        current = re.findall(r'<a href="([^"]+)" aria-current="page">', html)
        self.assertEqual(current, ["/es/accidentes/", "/es/accidentes/"])
        self.assertNotIn('/es/niveles/" aria-current', html)

    def test_aria_current_inside_more_menu(self):
        html = render("en", current="glossary")
        current = re.findall(r'<a href="([^"]+)" aria-current="page">', html)
        self.assertEqual(current, ["/en/glossary/", "/en/glossary/"])

    def test_mobile_menu_is_a_details_button(self):
        for lang, label in (("es", "Menú"), ("en", "Menu")):
            html = render(lang)
            self.assertIn(
                f'<details class="movil"><summary>{label}</summary><ul>', html
            )

    def test_language_switch_points_to_other_language(self):
        html = render("es", current="accidents")
        self.assertIn('<a href="/en/accidents/" lang="en" hreflang="en">English</a>', html)
        html = render("en", current="accidents")
        self.assertIn('<a href="/es/accidentes/" lang="es" hreflang="es">Spanish</a>', html)

    def test_language_switch_uses_given_paths_for_country_pages(self):
        paths = {"es": "/es/europa/espana/", "en": "/en/europe/spain/"}
        html = render("es", current="", paths=paths)
        self.assertIn('href="/en/europe/spain/"', html)


class MarcoFooterTest(unittest.TestCase):
    def test_footer_has_easy_read_link_es(self):
        html = render("es", current="map")
        self.assertIn('<a href="/es/mapa/?lectura-facil=1">Lectura fácil</a>', html)
        for label, href in FOOTER_ES.items():
            self.assertIn(f'<a href="{href}">{label}</a>', html)
        self.assertIn('<a href="/es/legal/">Aviso legal</a>', html)

    def test_footer_has_easy_read_link_en(self):
        html = render("en", current="map")
        self.assertIn('<a href="/en/map/?lectura-facil=1">Easy Read</a>', html)
        for label, href in FOOTER_EN.items():
            self.assertIn(f'<a href="{href}">{label}</a>', html)
        self.assertIn('<a href="/en/legal/">Legal notice</a>', html)

    def test_footer_easy_read_links_back_out(self):
        html = render("es", current="map", easy_read=True)
        self.assertIn('<a href="/es/mapa/?lectura-facil=0">Salir de lectura fácil</a>', html)

    def test_footer_marks_the_current_page(self):
        html = render("es", current="status")
        self.assertIn('<a href="/es/estado/" aria-current="page">Estado de las fuentes</a>', html)
        self.assertNotIn('/es/legal/" aria-current', html)
        html = render("en", current="status")
        self.assertIn('<a href="/en/estado/" aria-current="page">Source status</a>', html)
        html = render("es", current="legal")
        self.assertIn('<a href="/es/legal/" aria-current="page">Aviso legal</a>', html)

    def test_single_url_page_has_no_language_switch(self):
        paths = {"es": "/compartir/", "en": "/compartir/"}
        html = render("es", current="", paths=paths)
        self.assertNotIn('lang="en"', html)
        self.assertIsNone(whole_word("English", visible_text(html)))

    def test_heading_can_differ_from_the_title(self):
        html = marco.render_marco(
            "Estado de las fuentes — AutoDrive Atlas",
            "",
            "<p>Contenido</p>",
            heading="Estado de las fuentes",
        )
        self.assertIn("<title>Estado de las fuentes — AutoDrive Atlas</title>", html)
        self.assertIn("<h1>Estado de las fuentes</h1>", html)


class MarcoErrorTest(unittest.TestCase):
    def test_error_pages_use_the_shared_frame_in_both_languages(self):
        for lang, heading in (("es", "Página no encontrada"), ("en", "Page not found")):
            html = marco.render_error(404, lang)
            self.assertIn(f'<html lang="{lang}">', html)
            self.assertIn(f"<h1>{heading}</h1>", html)
            self.assertIn('<header class="cab">', html)
            self.assertIn('<nav class="menu"', html)
            self.assertIn('<footer class="pie">', html)
            self.assertIn(f'<link rel="stylesheet" href="{marco.STYLESHEET}">', html)
            self.assertNotIn("aria-current", html)

    def test_other_errors_show_a_generic_message(self):
        self.assertIn("No se pudo cargar la página", marco.render_error(500, "es"))
        self.assertIn("The page could not be loaded", marco.render_error(500, "en"))
        self.assertIn("The page could not be loaded", marco.render_error(503, "en"))

    def test_error_page_has_no_words_of_the_other_language(self):
        es_text, en_text = visible_text(marco.render_error(404, "es")), visible_text(
            marco.render_error(404, "en")
        )
        for word in EN_WORDS:
            self.assertIsNone(whole_word(word, es_text), word)
        for word in ES_WORDS:
            self.assertIsNone(whole_word(word, en_text), word)


class MarcoLanguageTest(unittest.TestCase):
    def test_spanish_page_has_no_english_frame_text(self):
        text = visible_text(render("es"))
        for word in EN_WORDS:
            self.assertIsNone(whole_word(word, text), word)

    def test_english_page_has_no_spanish_frame_text(self):
        text = visible_text(render("en"))
        for word in ES_WORDS:
            self.assertIsNone(whole_word(word, text), word)

    def test_page_links_stylesheet_and_language(self):
        html = render("es")
        self.assertIn('<html lang="es">', html)
        self.assertIn(f'<link rel="stylesheet" href="{marco.STYLESHEET}">', html)
        self.assertIn('<main class="ancho">', html)
        self.assertEqual(html.count("<h1>"), 1)

    def test_unknown_language_raises(self):
        with self.assertRaises(KeyError):
            render("fr")


class EstiloComunTest(unittest.TestCase):
    def test_tokens_and_fonts_copied_from_maqueta(self):
        css = CSS.read_text(encoding="utf-8")
        maqueta = MAQUETA.read_text(encoding="utf-8")
        root = re.search(r":root\s*\{([^}]*)\}", maqueta).group(1)
        tokens = re.findall(r"(--[\w-]+:\s*[^;]+);", root)
        self.assertGreater(len(tokens), 10)
        for token in tokens:
            self.assertIn(token + ";", css, token)
        for family in ("barlow-400", "barlow-600", "barlow-condensed-600", "barlow-condensed-700"):
            self.assertIn(f"url(fonts/{family}.woff2)", css)
            self.assertTrue((CSS.parent / "fonts" / f"{family}.woff2").is_file(), family)

    def test_header_footer_and_width_rules(self):
        css = CSS.read_text(encoding="utf-8")
        selectors = (
            ".ancho {",
            ".cab {",
            ".menu a, .menu summary {",
            ".pie {",
            ".movil summary {",
        )
        for selector in selectors:
            self.assertIn(selector, css, selector)
        # Zona pulsable de 44 px o más y menú móvil sin JavaScript.
        rule = re.search(r"\.movil summary \{([^}]*)\}", css).group(1)
        self.assertIn("min-height: 44px", rule)
        self.assertIn("@media (max-width: 62rem)", css)
        self.assertIn(".menu { display: none; }", css)
        self.assertIn(".movil { display: block;", css)


if __name__ == "__main__":
    unittest.main()
