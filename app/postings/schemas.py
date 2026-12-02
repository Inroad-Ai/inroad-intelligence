"""inroad-sourcing's jobs feed (GET /v1/jobs/feed), as read here. Unknown
fields are ignored so sourcing can add some without breaking this
service."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.profiles.schemas import ProfileIn


class JobItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    job_id: UUID
    domain: str
    provider: str
    board_token: str
    external_id: str
    title: str
    url: str
    locations: list[str] = []
    workplace_type: str | None = None
    department: str | None = None
    employment_type: str | None = None
    country: str | None = None
    posted_at: datetime | None = None
    first_seen_at: datetime
    last_seen_at: datetime
    description: str | None = None


class JobPage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[JobItem]
    next_cursor: str | None = None


class OpportunityIn(BaseModel):
    """Run the ranked read for one user. The user id is trusted only from
    an authenticated inroad-api.

    The Opportunities page is open to everyone, while a stored snapshot
    exists only for people who opted into alerts, so the caller sends the
    profile with the request. It is never written here: storing it would
    create a snapshot for someone who never opted in, and the matching
    cron scores every snapshot it finds."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    limit: int = Field(default=25, ge=1, le=100)
    profile: ProfileIn | None = None


class RelevanceOut(BaseModel):
    """What the posting asks for, split by whether the person has it.
    `stated` is false when the posting's text named no technology, and the
    two lists are then empty: nothing is claimed either way."""

    matched: list[str]
    missing: list[str]
    stated: bool


class OpportunityOut(BaseModel):
    job_id: UUID
    domain: str
    provider: str
    title: str
    url: str
    locations: list[str]
    country: str | None
    workplace_type: str | None
    employment_type: str | None
    posted_at: datetime | None
    first_seen_at: datetime
    score: float
    relevance: RelevanceOut
    # Why the person can work where this is, when the posting says.
    place: str | None


class NearMissOut(BaseModel):
    """Passed every gate but one. Shown apart, with the reason, so an
    empty page can say what stopped it."""

    job_id: UUID
    domain: str
    title: str
    url: str
    reason: str


class OpportunityPage(BaseModel):
    items: list[OpportunityOut]
    near_misses: list[NearMissOut]
    # How many stored postings were looked at, and how many passed every
    # gate, so a short page can explain itself.
    considered: int
    passed_gates: int
