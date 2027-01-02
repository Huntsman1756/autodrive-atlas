#!/usr/bin/env python3
"""Check availability of official source URLs in the regulatory catalog."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import storage  # noqa: E402
from app.catalog import DEFAULT_CATALOG_PATH, Catalog, load_catalog  # noqa: E402

USER_AGENT = "Mozilla/5.0 (compatible; AutoDriveAtlasLinkCheck/1.0; +https://autodrive.h1756.es/)"
BLOCKED_STATUSES = frozenset({403, 429})


def _request(url: str) -> urllib.request.Request:
    return urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
    )


def fetch_status(url: str, timeout: float = 20.0) -> int | None:
    """Return the HTTP status, or None when the portal blocks automated clients."""
    try:
        with urllib.request.urlopen(_request(url), timeout=timeout) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def fetch_document(url: str, timeout: float = 20.0) -> tuple[int | None, str | None]:
    """Return (HTTP status, sha256 of the body) or (status, None) when it cannot be read."""
    try:
        with urllib.request.urlopen(_request(url), timeout=timeout) as response:
            return int(response.status), hashlib.sha256(response.read()).hexdigest()
    except urllib.error.HTTPError as exc:
        return int(exc.code), None
    except (urllib.error.URLError, TimeoutError, OSError):
        return None, None


def classify_status(status: int | None) -> str:
    if status is None or status in BLOCKED_STATUSES:
        return "blocked"
    if 200 <= status < 400:
        return "ok"
    return "failed"


def check_catalog(
    entries: list[tuple[str, str]],
    fetcher: Callable[[str], int | None] = fetch_status,
) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for entry_id, url in entries:
        status = fetcher(url)
        results.append({"id": entry_id, "url": url, "status": status, "verdict": classify_status(status)})
    return results


def fixture_fetcher(fixture: dict[str, int | None]) -> Callable[[str], int | None]:
    def fetch(url: str) -> int | None:
        if url not in fixture:
            raise KeyError(f"url missing from recorded fixture: {url}")
        return fixture[url]

    return fetch


def check_documents(
    conn,
    catalog: Catalog,
    fetcher: Callable[[str], tuple[int | None, str | None]] | None = None,
    *,
    checked_at: str | None = None,
) -> list[dict[str, object]]:
    """Fetch every published official document and record source alerts for changes or outages.

    The original catalog provenance is never modified: previous evidence_hash and
    verified_at are kept in the new source check row so the alert history preserves them.
    """
    fetch = fetcher or fetch_document
    when = checked_at or datetime.now(UTC).isoformat(timespec="seconds")
    results: list[dict[str, object]] = []
    for entry in catalog.entries:
        prov = entry.provenance
        if prov.robots_blocked or prov.evidence_hash is None:
            continue
        status, digest = fetch(prov.source_url)
        verdict = classify_status(status)
        norm_id = entry.payload.id
        if verdict == "failed":
            error = f"HTTP {status}"
            storage.record_source_check(conn, prov.source_url, ok=False, error=error, checked_at=when)
        elif verdict == "blocked":
            pass
        elif digest is not None and digest != prov.evidence_hash:
            change = {
                "norm": norm_id,
                "previous_evidence_hash": prov.evidence_hash,
                "new_evidence_hash": digest,
                "previous_verified_at": prov.verified_at,
            }
            storage.record_source_check(
                conn,
                prov.source_url,
                ok=False,
                error=f"documento oficial cambiado ({norm_id})",
                checked_at=when,
                details={"document_change": change},
            )
            verdict = "changed"
        else:
            storage.record_source_check(conn, prov.source_url, ok=True, checked_at=when)
        results.append({"id": norm_id, "url": prov.source_url, "status": status, "verdict": verdict})
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default=str(DEFAULT_CATALOG_PATH))
    parser.add_argument("--fixture", help="recorded statuses JSON for offline verification")
    parser.add_argument("--db", help="SQLite database where changed or fallen official documents are alerted")
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args(argv)

    if args.fixture is None and os.environ.get("RUN_CHECKS_OFFLINE") == "1":
        print("-- SKIP: check_links needs network (RUN_CHECKS_OFFLINE=1)")
        return 0

    catalog = load_catalog(args.catalog)
    entries = [(entry.payload.id, entry.provenance.source_url) for entry in catalog.entries]
    if args.fixture:
        fixture = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
        results = check_catalog(entries, fixture_fetcher(fixture))
    else:
        results = check_catalog(entries, lambda url: fetch_status(url, args.timeout))

    failed = 0
    for item in results:
        print(f"-- {item['verdict'].upper()}: {item['id']} {item['status']} {item['url']}")
        if item["verdict"] == "failed":
            failed += 1
    if args.db and args.fixture is None:
        conn = storage.connect(args.db)
        try:
            for item in check_documents(conn, catalog, lambda url: fetch_document(url, args.timeout)):
                if item["verdict"] in ("changed", "failed"):
                    print(f"-- AVISO {item['verdict'].upper()}: {item['id']} {item['url']}")
                    failed += 1
        finally:
            conn.close()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
