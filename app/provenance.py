"""Mandatory provenance contract: no datum without verified official source."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _parse_verified_at(value: str) -> date:
    text = value.strip()
    if not text:
        raise ValueError("verified_at is required")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        if len(text) == 10:
            parsed = date.fromisoformat(text)
        else:
            parsed_dt = datetime.fromisoformat(text)
            parsed = parsed_dt.astimezone(UTC).date() if parsed_dt.tzinfo else parsed_dt.date()
    except ValueError as exc:
        raise ValueError("verified_at must be an ISO 8601 date or datetime") from exc
    if parsed > datetime.now(UTC).date():
        raise ValueError("verified_at cannot be in the future")
    return parsed


def _validate_source_url(value: str) -> str:
    text = value.strip()
    parsed = urlparse(text)
    if parsed.scheme != "https":
        raise ValueError("source_url must use https")
    host = (parsed.hostname or "").lower()
    if not host or "." not in host or host == "localhost" or host.endswith(".localhost"):
        raise ValueError("source_url must point to an official public domain")
    if parsed.username or parsed.password:
        raise ValueError("source_url must not contain credentials")
    return text


class Provenance(BaseModel):
    """Provenance block required on every stored or displayed record."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_url: str
    authority: str
    verified_at: str
    license: str
    evidence_hash: str | None = None
    robots_blocked: bool = False
    verificado: bool = True

    @field_validator("source_url")
    @classmethod
    def check_source_url(cls, value: str) -> str:
        return _validate_source_url(value)

    @field_validator("authority", "license")
    @classmethod
    def check_non_empty(cls, value: str, info) -> str:
        text = value.strip()
        if not text:
            raise ValueError(f"{info.field_name} is required")
        return text

    @field_validator("verified_at")
    @classmethod
    def check_verified_at(cls, value: str) -> str:
        _parse_verified_at(value)
        return value.strip()

    @field_validator("evidence_hash")
    @classmethod
    def check_evidence_hash(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip().lower()
        if not SHA256_RE.match(text):
            raise ValueError("evidence_hash must be a 64-char sha256 hex digest")
        return text

    @model_validator(mode="after")
    def check_robots_blocked_hash(self):
        if self.robots_blocked:
            if self.evidence_hash is not None:
                raise ValueError("robots_blocked sources must not store evidence_hash")
        elif self.evidence_hash is None:
            raise ValueError("evidence_hash is required unless robots_blocked is true")
        return self


class SourcedRecord(BaseModel):
    """A datum with its mandatory provenance."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    payload: dict
    provenance: Provenance

    @field_validator("kind")
    @classmethod
    def check_kind(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("kind is required")
        return text
