from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.profiles.schemas import ProfileIn
from app.queries.constants import DEFAULT_LIMIT, MAX_FILTERS, MAX_LIMIT

FilterValue = str | int | list[str]


class QueryIn(BaseModel):
    """A catalog query's filters, run for one user. The user id is trusted
    only from an authenticated inroad-api."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    filters: dict[str, FilterValue] = Field(max_length=MAX_FILTERS)
    limit: int = Field(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT)
    # The caller's current snapshot (same shape as PUT /v1/profiles). When
    # absent, the stored copy is used.
    profile: ProfileIn | None = None


class ResultOut(BaseModel):
    domain: str
    signal_id: UUID
    signal_type: str
    title: str
    url: str
    excerpt: str | None
    event_start: date | None
    observed_at: datetime
    score: float
    reasons: list[str]
    # How many matching signals this company has in the window.
    signal_count: int


class QueryResults(BaseModel):
    # False when the user has no profile snapshot: ranked by recency and
    # learned preferences only.
    personalized: bool
    applied_filters: dict[str, FilterValue]
    ignored_filters: list[str]
    matched: int
    # True when more candidates exist than were read (the oldest were left out).
    truncated: bool
    items: list[ResultOut]
