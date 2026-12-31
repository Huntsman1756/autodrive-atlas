#!/usr/bin/env python3
"""Validate the verified regulatory catalog schema and coverage."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import ValidationError  # noqa: E402

from app.catalog import DEFAULT_CATALOG_PATH, load_catalog  # noqa: E402


def main() -> int:
    try:
        catalog = load_catalog(DEFAULT_CATALOG_PATH)
    except (OSError, ValueError, ValidationError) as exc:
        print(f"catalog invalid: {exc}", file=sys.stderr)
        return 1
    print(f"-- OK: catalog {catalog.catalog_version} with {len(catalog.entries)} entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
