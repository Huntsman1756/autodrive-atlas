"""Parser/deduplicator/fetcher for official NHTSA SGO accident reports."""

from __future__ import annotations

import csv
import hashlib
import io
from typing import Any

import httpx

REPORT_ID = "Report ID"
REPORT_VERSION = "Report Version"
SAME_INCIDENT_ID = "Same Incident ID"
AUTOMATION_SYSTEM = "Automation System Engaged?"

NHTSA_SGO_URLS = (
    "https://static.nhtsa.gov/odi/ffdd/sgo-2021-01/SGO-2021-01_Incident_Reports_ADS.csv",
    "https://static.nhtsa.gov/odi/ffdd/sgo-2021-01/SGO-2021-01_Incident_Reports_ADAS.csv",
)


def version_key(raw: Any) -> tuple[int, str]:
    text = str(raw).strip()
    return (int(text), "") if text.isdigit() else (-1, text)


def _flatten(reports: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Accept raw reports or the grouped output so the function is idempotent."""
    flat: list[dict[str, Any]] = []
    for item in reports:
        if (
            isinstance(item, dict)
            and isinstance(item.get("reports"), list)
            and ("same_incident_id" in item or SAME_INCIDENT_ID in item)
            and REPORT_ID not in item
        ):
            flat.extend(item["reports"])
        else:
            flat.append(item)
    return flat


def _require(report: dict[str, Any], field: str) -> str:
    value = report.get(field)
    if value is None or str(value).strip() == "":
        raise ValueError(f"report is missing {field}")
    return str(value).strip()


def _incident_id(report: dict[str, Any]) -> str:
    """Same Incident ID, or empty string when the field is empty, absent or null."""
    value = report.get(SAME_INCIDENT_ID)
    return "" if value is None else str(value).strip()


def deduplicate_reports(reports: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate by (Report ID, Report Version) and group by Same Incident ID.

    Pure function: original report dicts are kept intact (no field merging).
    Higher Report Version replaces lower ones for the same Report ID; identical
    keys are a no-op (first observation wins). ADS and ADAS reports follow the
    same rules. A report without Same Incident ID is its own group, identified
    by its Report ID, without inventing a value for the empty field. Output is
    deterministically sorted and can be fed back in.
    """
    latest: dict[str, tuple[tuple[int, str], dict[str, Any]]] = {}
    for report in _flatten(reports):
        report_id = _require(report, REPORT_ID)
        version = version_key(_require(report, REPORT_VERSION))
        if report_id not in latest or version > latest[report_id][0]:
            latest[report_id] = (version, report)

    groups: dict[tuple[bool, str], list[dict[str, Any]]] = {}
    for version, report in latest.values():
        incident_id = _incident_id(report)
        key = (True, incident_id) if incident_id else (False, _require(report, REPORT_ID))
        groups.setdefault(key, []).append(report)

    grouped: list[dict[str, Any]] = []
    for key in sorted(groups):
        members = sorted(
            groups[key],
            key=lambda r: (_require(r, REPORT_ID), version_key(_require(r, REPORT_VERSION))),
        )
        grouped.append({"same_incident_id": key[1] if key[0] else "", "reports": members})
    return grouped


def fetch_reports(
    urls: tuple[str, ...] = NHTSA_SGO_URLS,
    *,
    client: httpx.Client | None = None,
    timeout: float = 30.0,
) -> tuple[list[dict[str, Any]], str]:
    """Download the official SGO CSV exports and return (rows, sha256 of raw bytes)."""
    http = client or httpx.Client(timeout=timeout)
    try:
        rows: list[dict[str, Any]] = []
        raw = b""
        for url in urls:
            response = http.get(url)
            response.raise_for_status()
            raw += response.content
            text = response.content.decode("utf-8-sig")
            rows.extend(csv.DictReader(io.StringIO(text)))
    finally:
        if client is None:
            http.close()
    return rows, hashlib.sha256(raw).hexdigest()
