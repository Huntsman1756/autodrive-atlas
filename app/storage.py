"""SQLite storage that rejects records without verified provenance."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from app.collector import REPORT_ID, REPORT_VERSION, SAME_INCIDENT_ID, version_key
from app.provenance import SourcedRecord

REPORT_KIND = "nhtsa_sgo_report"

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    source_url TEXT NOT NULL,
    authority TEXT NOT NULL,
    verified_at TEXT NOT NULL,
    license TEXT NOT NULL,
    evidence_hash TEXT NOT NULL,
    report_id TEXT,
    report_version TEXT,
    same_incident_id TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS records_report_unique
    ON records (kind, report_id) WHERE report_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS source_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    ok INTEGER NOT NULL,
    error TEXT NOT NULL DEFAULT ''
);
"""


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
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


def save_report(conn: sqlite3.Connection, record: SourcedRecord | dict[str, Any]) -> int:
    """Insert or update one NHTSA SGO report, keyed by (kind, Report ID).

    Same or older Report Version is a no-op; a newer one replaces the stored row.
    """
    validated = record if isinstance(record, SourcedRecord) else SourcedRecord.model_validate(record)
    prov = validated.provenance
    report_id = str(validated.payload[REPORT_ID]).strip()
    report_version = str(validated.payload[REPORT_VERSION]).strip()
    same_incident_id = str(validated.payload.get(SAME_INCIDENT_ID) or "").strip()
    payload = json.dumps(validated.payload, ensure_ascii=False, sort_keys=True)
    row = conn.execute(
        "SELECT id, report_version FROM records WHERE kind = ? AND report_id = ?",
        (validated.kind, report_id),
    ).fetchone()
    if row is not None and version_key(row["report_version"]) >= version_key(report_version):
        return int(row["id"])
    if row is not None:
        conn.execute(
            "UPDATE records SET payload = ?, source_url = ?, authority = ?, verified_at = ?, license = ?,"
            " evidence_hash = ?, report_version = ?, same_incident_id = ? WHERE id = ? AND kind = ?",
            (
                payload,
                prov.source_url,
                prov.authority,
                prov.verified_at,
                prov.license,
                prov.evidence_hash,
                report_version,
                same_incident_id,
                row["id"],
                validated.kind,
            ),
        )
        conn.commit()
        return int(row["id"])
    cur = conn.execute(
        "INSERT INTO records (kind, payload, source_url, authority, verified_at, license, evidence_hash,"
        " report_id, report_version, same_incident_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            validated.kind,
            payload,
            prov.source_url,
            prov.authority,
            prov.verified_at,
            prov.license,
            prov.evidence_hash,
            report_id,
            report_version,
            same_incident_id,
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
            "report_id": row["report_id"],
            "report_version": row["report_version"],
            "same_incident_id": row["same_incident_id"],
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


def record_source_check(
    conn: sqlite3.Connection, url: str, ok: bool, error: str = "", checked_at: str | None = None
) -> None:
    """Record one collector fetch outcome so /estado can alert on a fallen source."""
    conn.execute(
        "INSERT INTO source_checks (url, checked_at, ok, error) VALUES (?, ?, ?, ?)",
        (url, checked_at or datetime.now(UTC).isoformat(timespec="seconds"), 1 if ok else 0, str(error)),
    )
    conn.commit()


def latest_source_checks(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Latest recorded check per source URL, keyed by URL."""
    rows = conn.execute("SELECT id, url, checked_at, ok, error FROM source_checks ORDER BY checked_at, id").fetchall()
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        latest[row["url"]] = {"checked_at": row["checked_at"], "ok": bool(row["ok"]), "error": row["error"]}
    return latest


def count_reports_without_incident_id(conn: sqlite3.Connection) -> int:
    """Stored reports whose Same Incident ID is empty, missing or null."""
    row = conn.execute(
        "SELECT COUNT(*) FROM records WHERE kind = ? AND (same_incident_id IS NULL OR TRIM(same_incident_id) = '')",
        (REPORT_KIND,),
    ).fetchone()
    return int(row[0])


def last_verified_at(conn: sqlite3.Connection, url: str) -> str | None:
    """Most recent verified_at provenance stored for records fetched from url."""
    row = conn.execute(
        "SELECT MAX(verified_at) FROM records WHERE kind = ? AND source_url = ?", (REPORT_KIND, url)
    ).fetchone()
    return row[0]
