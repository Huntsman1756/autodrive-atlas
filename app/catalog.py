"""Verified official regulatory catalog schema and loader.

Provenance evidence_hash is the sha256 of the fetched official document. When the
official portal blocks automated clients, the record sets robots_blocked instead
of pretending a citation hash is the document fingerprint.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.provenance import Provenance

DEFAULT_CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "catalog.json"

JURISDICTION_REGION: dict[str, str] = {
    "UNECE": "europe",
    "EU": "europe",
    "DE": "europe",
    "UK": "europe",
    "ES": "europe",
    "FR": "europe",
    "JP": "asia",
    "CN": "asia",
    "KR": "asia",
    "SG": "asia",
    "US-FED": "us",
    "US-CA": "us",
}
REQUIRED_JURISDICTIONS = frozenset(JURISDICTION_REGION)
# Country ISO codes whose rules live under one or more catalog jurisdictions.
COUNTRY_JURISDICTIONS: dict[str, tuple[str, ...]] = {
    "GB": ("UK",),
    "US": ("US-CA", "US-FED"),
}


def jurisdictions_for_country(code: str) -> tuple[str, ...]:
    return COUNTRY_JURISDICTIONS.get(code, (code,))
SAE_LEVELS = frozenset({"L0", "L1", "L2", "L3", "L4", "L5"})
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class CatalogPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    jurisdiction: str
    region: Literal["europe", "asia", "us"]
    instrument: str
    sae_levels: tuple[str, ...]
    status: Literal["in_force", "adopted", "framework", "pilot"]
    summary: str
    summary_es: str | None = None
    effective_date: str | None = None

    @field_validator("id")
    @classmethod
    def check_id(cls, value: str) -> str:
        text = value.strip()
        if not ID_RE.match(text):
            raise ValueError("id must be a lowercase hyphenated slug")
        return text

    @field_validator("jurisdiction")
    @classmethod
    def check_jurisdiction(cls, value: str) -> str:
        if value not in JURISDICTION_REGION:
            raise ValueError(f"unknown jurisdiction: {value}")
        return value

    @field_validator("instrument", "summary")
    @classmethod
    def check_non_empty(cls, value: str, info) -> str:
        text = value.strip()
        if not text:
            raise ValueError(f"{info.field_name} is required")
        return text

    @field_validator("effective_date")
    @classmethod
    def check_effective_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        from datetime import date

        date.fromisoformat(value)
        return value

    @field_validator("sae_levels")
    @classmethod
    def check_sae_levels(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value:
            raise ValueError("at least one SAE level is required")
        if len(set(value)) != len(value):
            raise ValueError("duplicate SAE level")
        unknown = [level for level in value if level not in SAE_LEVELS]
        if unknown:
            raise ValueError(f"unknown SAE levels: {unknown}")
        return value

    @model_validator(mode="after")
    def check_region_matches_jurisdiction(self):
        expected = JURISDICTION_REGION[self.jurisdiction]
        if self.region != expected:
            raise ValueError(f"region {self.region!r} does not match jurisdiction {self.jurisdiction!r}")
        return self


class CatalogEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["regulation", "guidance"]
    payload: CatalogPayload
    provenance: Provenance


class Catalog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    catalog_version: str
    entries: tuple[CatalogEntry, ...] = Field(min_length=1)

    @field_validator("catalog_version")
    @classmethod
    def check_version(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("catalog_version is required")
        return text

    @field_validator("entries")
    @classmethod
    def check_unique_ids_and_coverage(cls, value: tuple[CatalogEntry, ...]) -> tuple[CatalogEntry, ...]:
        ids = [entry.payload.id for entry in value]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate catalog entry id")
        missing = sorted(REQUIRED_JURISDICTIONS - {entry.payload.jurisdiction for entry in value})
        if missing:
            raise ValueError(f"catalog missing required jurisdictions: {missing}")
        return value


def load_catalog(path: Path | str = DEFAULT_CATALOG_PATH) -> Catalog:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Catalog.model_validate(data)
