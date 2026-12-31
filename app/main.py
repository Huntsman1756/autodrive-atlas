"""Minimal FastAPI surface validating provenance on write and read."""

from __future__ import annotations

import os
import sqlite3
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse

from app import storage
from app.provenance import Provenance, SourcedRecord

DB_PATH = os.environ.get("AUTODRIVE_DB", "data/autodrive.db")

app = FastAPI(title="AutoDrive Atlas API")


def get_conn():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = storage.connect(DB_PATH)
    try:
        yield conn
    finally:
        conn.close()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/records")
def records(conn: Annotated[sqlite3.Connection, Depends(get_conn)]) -> dict[str, object]:
    items = storage.list_records(conn)
    for item in items:
        Provenance.model_validate(item["provenance"])
    return {"records": items}


@app.post("/api/v1/records", status_code=201)
def create_record(record: SourcedRecord, conn: Annotated[sqlite3.Connection, Depends(get_conn)]) -> JSONResponse:
    try:
        record_id = storage.save_record(conn, record)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return JSONResponse(status_code=201, content={"id": record_id})
