"""Minimal FastAPI surface validating provenance on write and read."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import collector, marco, share, status, storage, web
from app.provenance import Provenance, SourcedRecord

DB_PATH = os.environ.get("AUTODRIVE_DB", "data/autodrive.db")
REPORT_KIND = storage.REPORT_KIND

app = FastAPI(title="AutoDrive Atlas API")


def get_conn():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = storage.connect(DB_PATH)
    try:
        yield conn
    finally:
        conn.close()


app.include_router(web.build_router(get_conn))


class LongCacheStatic(StaticFiles):
    """Static assets keep a long cache; the fingerprinted URL makes it immutable, and
    estilo.css is served with the version of each font baked in."""

    def file_response(self, full_path, stat_result, scope, status_code=200):
        cache = "public, max-age=31536000, immutable" if scope.get("query_string") else "public, max-age=31536000"
        if str(full_path).endswith(".css"):
            return Response(
                marco.stylesheet_text(),
                media_type="text/css",
                status_code=status_code,
                headers={"Cache-Control": cache},
            )
        response = super().file_response(full_path, stat_result, scope, status_code)
        response.headers["Cache-Control"] = cache
        return response


app.mount("/static", LongCacheStatic(directory=Path(__file__).resolve().parent / "static"), name="static")


def _error_lang(path: str) -> str:
    return "en" if path == "/en" or path.startswith("/en/") else "es"


def _wants_json(path: str) -> bool:
    return path.startswith("/api/") or path.endswith(".json")


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
    """Error pages (404 and the rest) carry the shared header, menu and footer."""
    if _wants_json(request.url.path):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    page = marco.render_error(exc.status_code, _error_lang(request.url.path))
    return HTMLResponse(page, status_code=exc.status_code)


@app.exception_handler(Exception)
async def server_error(request: Request, exc: Exception) -> Response:
    if _wants_json(request.url.path):
        return JSONResponse({"detail": "Internal Server Error"}, status_code=500)
    page = marco.render_error(500, _error_lang(request.url.path))
    return HTMLResponse(page, status_code=500)


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    """The site lives under /es/ and /en/; the bare domain goes to Spanish."""
    return RedirectResponse("/es/", status_code=302)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/estado.json")
def estado_json(conn: Annotated[sqlite3.Connection, Depends(get_conn)]) -> dict[str, object]:
    """Machine-readable source status with freshness, outage and changed-document alerts."""
    return status.build_status(conn)


@app.get("/status.json")
def status_json(conn: Annotated[sqlite3.Connection, Depends(get_conn)]) -> dict[str, object]:
    """Alias of /estado.json, alongside the rest of official sources."""
    return status.build_status(conn)


@app.get("/estado", response_class=HTMLResponse)
def estado(conn: Annotated[sqlite3.Connection, Depends(get_conn)]) -> HTMLResponse:
    """Human-readable source status page, rendered without JavaScript."""
    return HTMLResponse(status.render_html(status.build_status(conn)))


@app.get("/compartir.json")
def compartir_json(conn: Annotated[sqlite3.Connection, Depends(get_conn)]) -> dict[str, object]:
    """Shareable monthly figure with its five fixed fields, computed from stored official reports."""
    data = share.build_share(storage.iter_incidents(conn), base_url=web.BASE_URL)
    if data is None:
        raise HTTPException(status_code=404, detail="no closed month yet")
    return data


@app.get("/compartir/", response_class=HTMLResponse)
def compartir(conn: Annotated[sqlite3.Connection, Depends(get_conn)]) -> HTMLResponse:
    """Fixed page explaining the monthly figure, same text and number as /compartir.json."""
    data = share.build_share(storage.iter_incidents(conn), base_url=web.BASE_URL)
    if data is None:
        raise HTTPException(status_code=404, detail="no closed month yet")
    return HTMLResponse(share.render_page(data, base_url=web.BASE_URL))


@app.get("/api/v1/records")
def records(
    conn: Annotated[sqlite3.Connection, Depends(get_conn)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, object]:
    items = storage.list_records(conn, limit=limit, offset=offset)
    for item in items:
        Provenance.model_validate(item["provenance"])
    return {"total": storage.count_records(conn), "limit": limit, "offset": offset, "records": items}


@app.post("/api/v1/records", status_code=201)
def create_record(record: SourcedRecord, conn: Annotated[sqlite3.Connection, Depends(get_conn)]) -> JSONResponse:
    try:
        record_id = storage.save_record(conn, record)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return JSONResponse(status_code=201, content={"id": record_id})


def update_accidents(
    conn: sqlite3.Connection,
    *,
    client=None,
    urls: tuple[str, ...] = collector.NHTSA_SGO_URLS,
) -> dict[str, int]:
    """Fetch official NHTSA SGO reports, deduplicate them and store them idempotently."""
    try:
        rows, digest = collector.fetch_reports(urls, client=client)
    except Exception as exc:
        for url in urls:
            storage.record_source_check(conn, url, ok=False, error=str(exc))
        raise
    for url in urls:
        storage.record_source_check(conn, url, ok=True)
    grouped = collector.deduplicate_reports(rows)
    provenance = {
        "source_url": urls[0],
        "authority": "NHTSA",
        "verified_at": datetime.now(UTC).date().isoformat(),
        "license": "public-domain",
        "evidence_hash": digest,
    }
    reports = 0
    for group in grouped:
        for report in group["reports"]:
            storage.save_report(conn, {"kind": REPORT_KIND, "payload": report, "provenance": provenance})
            reports += 1
    return {"reports": reports, "stored": storage.count_records(conn)}


if __name__ == "__main__":
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    connection = storage.connect(DB_PATH)
    try:
        print(json.dumps(update_accidents(connection)))
    finally:
        connection.close()
