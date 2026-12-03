from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.matching.constants import FeedbackAction


class EvidenceOut(BaseModel):
    """One public signal about the matched company."""

    signal_id: UUID
    signal_type: str
    title: str
    url: str
    happened_on: date


class MatchOut(BaseModel):
    match_id: UUID
    user_id: UUID
    signal_id: UUID
    domain: str
    kind: str
    signal_type: str
    provider: str
    title: str
    url: str
    excerpt: str | None
    event_start: date | None
    score: float
    reasons: list[str]
    # How strongly the company's evidence says it is hiring, 0 to 1; null on
    # matches made before it was scored.
    intent: float | None = None
    evidence: list[EvidenceOut] = []
    created_at: datetime


class MatchPage(BaseModel):
    items: list[MatchOut]
    # The last item's position, or the request's own cursor when the page is
    # empty; null only before any match exists.
    next_cursor: str | None = None


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    match_id: UUID
    action: FeedbackAction
