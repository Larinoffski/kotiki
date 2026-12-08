"""Metering event fields and privacy-safe player identifiers."""

from datetime import datetime
from hashlib import sha256
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

TenantId = Annotated[
    str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")
]
SubjectId = Annotated[
    str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")
]
Meter = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")]
Quantity = Annotated[StrictInt, Field(ge=0, le=9_007_199_254_740_991)]


class CatPlacementEvent(BaseModel):
    """The subset of Gohl's Event contract used for cat placements."""

    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    tenant_id: TenantId
    subject_id: SubjectId
    meter: Meter
    quantity: Quantity
    occurred_at: datetime

    @field_validator("occurred_at")
    @classmethod
    def require_timezone(cls, occurred_at: datetime) -> datetime:
        if occurred_at.tzinfo is None or occurred_at.utcoffset() is None:
            raise ValueError("occurred_at must include a timezone offset")
        return occurred_at


def metering_subject_id(player_id: UUID) -> str:
    """Return a stable, domain-separated pseudonym instead of the session UUID."""
    return sha256(b"kotiki:metering:subject:v1:" + player_id.bytes).hexdigest()
