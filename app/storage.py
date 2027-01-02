"""SQLite storage that rejects records without verified provenance."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

from app.collector import (
    AUTOMATION_SYSTEM,
    REPORT_ID,
    REPORT_VERSION,
    SAME_INCIDENT_ID,
    version_key,
)
from app.provenance import SourcedRecord

REPORT_KIND = "nhtsa_sgo_report"
INCIDENT_FIELDS = (
    REPORT_ID,
    SAME_INCIDENT_ID,
    "Incident Date",
    "Report Submission Date",
    AUTOMATION_SYSTEM,
)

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
    error TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '{}'
);
"""


def connect(db_path: str) -> sqlite3.Connection:
    # FastAPI may open the connection in one worker thread and use it in another;
    # each request has its own connection, so two requests never share it.
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(source_checks)")}
    if "details" not in columns:
        conn.execute("ALTER TABLE source_checks ADD COLUMN details TEXT NOT NULL DEFAULT '{}'")
        conn.commit()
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


def iter_incidents(conn: sqlite3.Connection) -> Iterator[dict[str, Any]]:
    """Only the fields the monthly figure needs; whole reports do not fit in memory per visit."""
    paths = [f'$."{name}"' for name in INCIDENT_FIELDS]
    columns = ", ".join("json_extract(payload, ?)" for _ in paths)
    rows = conn.execute(f"SELECT {columns}, verified_at, source_url FROM records", paths)
    for row in rows:
        values = tuple(row)
        yield {
            "payload": dict(zip(INCIDENT_FIELDS, values[:-2], strict=True)),
            "verified_at": values[-2],
            "source_url": values[-1],
        }


def count_records(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM records").fetchone()[0])


def list_records(conn: sqlite3.Connection, *, limit: int = -1, offset: int = 0) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM records ORDER BY id LIMIT ? OFFSET ?", (limit, offset)).fetchall()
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
    conn: sqlite3.Connection,
    url: str,
    ok: bool,
    error: str = "",
    checked_at: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Record one source check outcome so /estado can alert on a fallen or changed source."""
    conn.execute(
        "INSERT INTO source_checks (url, checked_at, ok, error, details) VALUES (?, ?, ?, ?, ?)",
        (
            url,
            checked_at or datetime.now(UTC).isoformat(timespec="seconds"),
            1 if ok else 0,
            str(error),
            json.dumps(details or {}, ensure_ascii=False, sort_keys=True),
        ),
    )
    conn.commit()


def latest_source_checks(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Latest recorded check per source URL, keyed by URL."""
    rows = conn.execute(
        "SELECT id, url, checked_at, ok, error, details FROM source_checks ORDER BY checked_at, id"
    ).fetchall()
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        latest[row["url"]] = {
            "checked_at": row["checked_at"],
            "ok": bool(row["ok"]),
            "error": row["error"],
            "details": json.loads(row["details"] or "{}"),
        }
    return latest


def count_reports(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COUNT(*) FROM records WHERE kind = ?", (REPORT_KIND,)).fetchone()
    return int(row[0])


def count_reports_without_incident_id(conn: sqlite3.Connection) -> int:
    """Stored reports whose Same Incident ID is empty, missing or null."""
    row = conn.execute(
        "SELECT COUNT(*) FROM records WHERE kind = ? AND (same_incident_id IS NULL OR TRIM(same_incident_id) = '')",
        (REPORT_KIND,),
    ).fetchone()
    return int(row[0])


def source_check_history(conn: sqlite3.Connection, url: str) -> list[dict[str, Any]]:
    """Every recorded check for one URL, oldest first, so previous provenance is not lost."""
    rows = conn.execute(
        "SELECT checked_at, ok, error, details FROM source_checks WHERE url = ? ORDER BY checked_at, id",
        (url,),
    ).fetchall()
    return [
        {
            "checked_at": row["checked_at"],
            "ok": bool(row["ok"]),
            "error": row["error"],
            "details": json.loads(row["details"] or "{}"),
        }
        for row in rows
    ]


def last_verified_at(conn: sqlite3.Connection, url: str) -> str | None:
    """Most recent verified_at provenance stored for records fetched from url."""
    row = conn.execute(
        "SELECT MAX(verified_at) FROM records WHERE kind = ? AND source_url = ?", (REPORT_KIND, url)
    ).fetchone()
    return row[0]
