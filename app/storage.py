"""SQLite storage that rejects records without verified provenance."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.provenance import SourcedRecord

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    source_url TEXT NOT NULL,
    authority TEXT NOT NULL,
    verified_at TEXT NOT NULL,
    license TEXT NOT NULL,
    evidence_hash TEXT NOT NULL
);
"""


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    return conn


def save_record(conn: sqlite3.Connection, record: SourcedRecord | dict[str, Any]) -> int:
    """Validate provenance strictly and insert the record; invalid input raises."""
    validated = record if isinstance(record, SourcedRecord) else SourcedRecord.model_validate(record)
    prov = validated.provenance
    cur = conn.execute(
        "INSERT INTO records (kind, payload, source_url, authority, verified_at, license, evidence_hash)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            validated.kind,
            json.dumps(validated.payload, ensure_ascii=False, sort_keys=True),
            prov.source_url,
            prov.authority,
            prov.verified_at,
            prov.license,
            prov.evidence_hash,
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def list_records(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM records ORDER BY id").fetchall()
    return [
        {
            "id": row["id"],
            "kind": row["kind"],
            "payload": json.loads(row["payload"]),
            "provenance": {
                "source_url": row["source_url"],
                "authority": row["authority"],
                "verified_at": row["verified_at"],
                "license": row["license"],
                "evidence_hash": row["evidence_hash"],
            },
        }
        for row in rows
    ]
