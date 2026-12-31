#!/usr/bin/env python3
"""Check availability of official source URLs in the regulatory catalog."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.catalog import DEFAULT_CATALOG_PATH, load_catalog  # noqa: E402

USER_AGENT = "Mozilla/5.0 (compatible; AutoDriveAtlasLinkCheck/1.0; +https://autodrive.h1756.es/)"
BLOCKED_STATUSES = frozenset({403, 429})


def fetch_status(url: str, timeout: float = 20.0) -> int | None:
    """Return the HTTP status, or None when the portal blocks automated clients."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default=str(DEFAULT_CATALOG_PATH))
    parser.add_argument("--fixture", help="recorded statuses JSON for offline verification")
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
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
