"""Multi-device, multi-browser QA matrix (issue #69, part 1).

Playwright projects: chromium, firefox and webkit. Every case walks the full
matrix of 3 viewports (390, 768, 1440 CSS px) x 2 color schemes x 2 languages.
Chromium runs locally; firefox and webkit run in CI (CI=1 or QA_ALL_BROWSERS=1).
"""

import itertools
import os
import re
import shutil
import tempfile
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from app import web
from app.catalog import DEFAULT_CATALOG_PATH
from app.comparador import DEFAULT_COMPARADOR_PATH, cargar_comparador
from app.map_data import DEFAULT_MAP_PATH, cargar_paises

PROJECTS = ("chromium", "firefox", "webkit")
VIEWPORTS = (390, 768, 1440)
SCHEMES = ("light", "dark")
LANGUAGES = ("es", "en")
PAGES = {
    "home": {"es": "/es/", "en": "/en/"},
    "comparison": {"es": "/es/comparativa/", "en": "/en/comparison/"},
    "map": {"es": "/es/mapa/", "en": "/en/map/"},
}
TITLES = {
    "home": "home_title",
    "comparison": "comparison_title",
    "map": "map_title",
}
RGB = re.compile(r"rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)")


def ci_runs_all_browsers(env=None):
    """CI (or QA_ALL_BROWSERS=1) enables firefox and webkit on top of chromium."""
    env = os.environ if env is None else env
    return bool(env.get("CI") or env.get("QA_ALL_BROWSERS"))


def browser_installed(name):
    """True only when Playwright's browser binary for `name` exists locally."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False
    pw = sync_playwright().start()
    try:
        return Path(getattr(pw, name).executable_path).exists()
    finally:
        pw.stop()


def _parse_rgb(value):
    match = RGB.fullmatch(value.strip())
    if not match:
        raise AssertionError(f"expected an rgb() color, got {value!r}")
    r, g, b, alpha = match.groups()
    return float(r), float(g), float(b), 1.0 if alpha is None else float(alpha)


def _luminance(color):
    r, g, b, _ = _parse_rgb(color)
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class _StaticSite:
    """Serves the rendered pages locally so navigation between them is real."""

    def __init__(self, pages):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        for (key, lang), html in pages.items():
            target = root / PAGES[key][lang].strip("/") / "index.html"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(html, encoding="utf-8")
        shutil.copytree(
            Path(__file__).resolve().parent.parent / "app" / "static",
            root / "static",
        )
        handler = partial(_QuietHandler, directory=str(root))
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.base_url = f"http://127.0.0.1:{self._httpd.server_address[1]}"
        threading.Thread(target=self._httpd.serve_forever, daemon=True).start()

    def stop(self):
        self._httpd.shutdown()
        self._httpd.server_close()
        self._tmp.cleanup()


def _render_pages():
    catalog = web.load_catalog(DEFAULT_CATALOG_PATH)
    paises = cargar_paises(DEFAULT_MAP_PATH)
    comparador = cargar_comparador(DEFAULT_COMPARADOR_PATH)
    pages = {}
    for lang in LANGUAGES:
        pages[("home", lang)] = web.render_home(catalog, lang)
        pages[("comparison", lang)] = web.render_comparison(catalog, lang)
        pages[("map", lang)] = web.render_map(paises, lang)
    return pages


class QaMatrixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = _StaticSite(_render_pages())

    @classmethod
    def tearDownClass(cls):
        cls.site.stop()

    def test_playwright_projects_cover_three_browsers(self):
        from playwright.sync_api import sync_playwright

        for required in ("chromium", "firefox", "webkit"):
            self.assertIn(required, PROJECTS, f"PROJECTS must cover {required}")
        pw = sync_playwright().start()
        try:
            for name in PROJECTS:
                self.assertTrue(hasattr(pw, name), f"Playwright offers no project {name!r}")
        finally:
            pw.stop()
        # PROJECTS is the single source of the matrix tests: one method per project.
        self.assertEqual(
            {n[len("test_matrix_"):] for n in dir(QaMatrixTest) if n.startswith("test_matrix_")},
            set(PROJECTS),
        )

    def test_ci_runs_the_three_browsers(self):
        self.assertTrue(ci_runs_all_browsers({"CI": "1"}))
        self.assertTrue(ci_runs_all_browsers({"QA_ALL_BROWSERS": "1"}))
        self.assertFalse(ci_runs_all_browsers({}))

    def _run_matrix(self, browser_name):
        from playwright.sync_api import sync_playwright

        pw = sync_playwright().start()
        try:
            browser = getattr(pw, browser_name).launch()
        except Exception:
            pw.stop()
            raise
        try:
            for width, scheme, lang in itertools.product(VIEWPORTS, SCHEMES, LANGUAGES):
                label = f"{browser_name} {width}px {scheme} {lang}"
                with self.subTest(browser=browser_name, width=width, scheme=scheme, lang=lang):
                    context = browser.new_context(
                        viewport={"width": width, "height": 900},
                        color_scheme=scheme,
                    )
                    try:
                        page = context.new_page()
                        self._check_listing_and_nav(page, lang, scheme, label)
                        self._check_map(page, lang, scheme, label)
                        self._goto(page, "comparison", lang)
                        self._check_page(page, "comparison", lang, scheme, label)
                    finally:
                        context.close()
        finally:
            browser.close()
            pw.stop()

    def _goto(self, page, key, lang):
        page.goto(f"{self.site.base_url}{PAGES[key][lang]}", wait_until="load")

    def _check_page(self, page, key, lang, scheme, label):
        self.assertEqual(page.evaluate("document.documentElement.lang"), lang, label)
        self.assertEqual(page.title(), web.TEXT[lang][TITLES[key]], label)
        main = page.locator("main")
        self.assertTrue(main.is_visible(), label)
        box = main.bounding_box()
        self.assertTrue(box and box["width"] > 0 and box["height"] > 0, label)
        self.assertTrue(page.locator("main h1").inner_text().strip(), label)
        self._check_visible_text(page, scheme, label)

    def _check_listing_and_nav(self, page, lang, scheme, label):
        self._goto(page, "home", lang)
        self._check_page(page, "home", lang, scheme, label)
        # Navigation menu: every link is visible and clicking one loads the map.
        mobile = page.locator(".movil").is_visible()
        if mobile:
            page.click(".movil > summary")
            links = page.locator(".movil ul a")
            map_link = f'.movil ul a[href="{PAGES["map"][lang]}"]'
        else:
            links = page.locator(".menu > a")
            map_link = f'.menu > a[href="{PAGES["map"][lang]}"]'
        self.assertGreaterEqual(links.count(), 5, label)
        for index in range(links.count()):
            self.assertTrue(links.nth(index).is_visible(), f"{label} nav link {index}")
        page.click(map_link)
        page.wait_for_load_state("load")
        self.assertEqual(urlparse(page.url).path, PAGES["map"][lang], label)
        self.assertEqual(page.title(), web.TEXT[lang]["map_title"], label)

    def _check_map(self, page, lang, scheme, label):
        self._check_page(page, "map", lang, scheme, label)
        svg = page.locator("svg.world-map")
        self.assertTrue(svg.is_visible(), label)
        box = svg.bounding_box()
        self.assertTrue(box and box["width"] > 0 and box["height"] > 0, label)
        page.eval_on_selector(
            'path[data-iso="ES"]',
            "el => el.dispatchEvent(new MouseEvent('click', {bubbles: true}))",
        )
        card = page.inner_text("#map-card")
        self.assertIn("España" if lang == "es" else "Spain", card, label)
        seal = page.locator(".map-table .seal").first
        target = seal.get_attribute("popovertarget")
        self.assertTrue(target, label)
        seal.click()
        self.assertTrue(
            page.evaluate("id => document.getElementById(id).matches(':popover-open')", target),
            f"{label} popover must open",
        )
        page.keyboard.press("Escape")
        self.assertFalse(
            page.evaluate("id => document.getElementById(id).matches(':popover-open')", target),
            f"{label} popover must close",
        )

    def _check_visible_text(self, page, scheme, label):
        colors = page.evaluate(
            """() => {
              const title = document.querySelector('main h1');
              const body = getComputedStyle(document.body);
              const text = getComputedStyle(title);
              return {
                text: text.color,
                bg: body.backgroundColor,
                dark: window.matchMedia('(prefers-color-scheme: dark)').matches,
              };
            }"""
        )
        self.assertEqual(colors["dark"], scheme == "dark", label)
        text_rgb = _parse_rgb(colors["text"])
        bg_rgb = _parse_rgb(colors["bg"])
        self.assertEqual(bg_rgb[3], 1.0, f"{label} opaque background")
        self.assertNotEqual(text_rgb[:3], bg_rgb[:3], f"{label} text must contrast with background")
        if scheme == "dark":
            self.assertLess(_luminance(colors["bg"]), _luminance(colors["text"]), label)
        else:
            self.assertGreater(_luminance(colors["bg"]), _luminance(colors["text"]), label)


def _skip_reason(browser_name):
    if browser_name == "chromium":
        return None
    if not ci_runs_all_browsers():
        return f"{browser_name} runs in CI (set CI=1 or QA_ALL_BROWSERS=1)"
    if not browser_installed(browser_name):
        return f"playwright {browser_name} binary is not installed"
    return None


def _matrix_test(browser_name):
    def test(self):
        self._run_matrix(browser_name)

    test.__name__ = f"test_matrix_{browser_name}"
    reason = _skip_reason(browser_name)
    return unittest.skip(reason)(test) if reason else test


for _project in PROJECTS:
    setattr(QaMatrixTest, f"test_matrix_{_project}", _matrix_test(_project))


if __name__ == "__main__":
    unittest.main()
