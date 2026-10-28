from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.matching.constants import FeedbackAction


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
