"""inroad-sourcing's signal feed (GET /v1/company-signals/feed), as read
here. Unknown fields are ignored so sourcing can add some without breaking
this service."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class FeedEventDate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    start: date
    precision: str
    basis: str


class FeedItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    signal_id: UUID
    domain: str
    signal_type: str
    provider: str
    claim_source: str
    title: str
    url: str
    excerpt: str | None = None
    event_date: FeedEventDate | None = None
    is_current: bool
    created_at: datetime


class FeedPage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[FeedItem]
    next_cursor: str | None = None
