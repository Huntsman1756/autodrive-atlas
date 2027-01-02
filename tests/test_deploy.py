"""Ficheros de despliegue: sin root, solo lectura desde internet y oculto a buscadores."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = (ROOT / "deploy" / "compose.production.yml").read_text(encoding="utf-8")


def test_dockerfile_runs_the_real_app_as_non_root():
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "\nUSER 10001:10001\n" in text
    assert '"app.main:app"' in text


def test_dockerfile_copies_the_static_assets_with_their_fonts():
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY app/static app/static" in text
    assert (ROOT / "app" / "static" / "estilo.css").is_file()
    assert list((ROOT / "app" / "static" / "fonts").glob("*.woff2"))


def test_compose_follows_the_deploy_recipe():
    for piece in (
        "context: ..",
        "dockerfile: Dockerfile",
        "image: autodrive-web:${RELEASE:?}",
        "healthcheck:",
        "external: true",
        "redirectscheme.scheme=https",
    ):
        assert piece in COMPOSE


def test_public_route_is_read_only_and_hidden_until_launch():
    rule = "autodrive-https.rule=Host(`autodrive.h1756.es`) && (Method(`GET`) || Method(`HEAD`))"
    assert rule in COMPOSE
    assert "X-Robots-Tag=noindex, nofollow" in COMPOSE


def test_checks_validate_the_compose_file():
    checks = (ROOT / "scripts" / "ci" / "run-checks.sh").read_text(encoding="utf-8")
    assert "RELEASE=ci docker compose -f deploy/compose.production.yml config -q" in checks


def test_bare_domain_leads_to_the_spanish_home():
    response = TestClient(app).get("/", follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (302, "/es/")
