#!/usr/bin/env python3
"""Validate the verified regulatory catalog and the country map dataset."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import ValidationError  # noqa: E402

from app.catalog import DEFAULT_CATALOG_PATH, load_catalog  # noqa: E402
from app.map_data import DEFAULT_MAP_PATH, DEFAULT_WORLD_ATLAS_PATH, cargar_paises, cargar_topojson  # noqa: E402


def main() -> int:
    try:
        catalog = load_catalog(DEFAULT_CATALOG_PATH)
    except (OSError, ValueError, ValidationError) as exc:
        print(f"catalog invalid: {exc}", file=sys.stderr)
        return 1
    print(f"-- OK: catalog {catalog.catalog_version} with {len(catalog.entries)} entries")
    try:
        paises = cargar_paises(DEFAULT_MAP_PATH)
    except (OSError, ValueError, ValidationError) as exc:
        print(f"map dataset invalid: {exc}", file=sys.stderr)
        return 1
    print(f"-- OK: map dataset with {len(paises)} countries")
    try:
        geometrias = cargar_topojson(DEFAULT_WORLD_ATLAS_PATH)
    except (OSError, ValueError) as exc:
        print(f"world-atlas TopoJSON invalid: {exc}", file=sys.stderr)
        return 1
    print(f"-- OK: world-atlas TopoJSON with {len(geometrias)} geometries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
