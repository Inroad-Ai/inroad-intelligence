"""Reads inroad-sourcing's signal feed into `opportunities`
(inroad-docs opportunity-feed.md 3.1). Each run starts a lookback before
the newest item seen, because a row can commit behind a reader's position;
a re-read replaces what was stored: sourcing can revise a signal, and
assesses its currency at read time."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from app.core.database import SessionFactory
from app.opportunities import repository
from app.opportunities.client import SourcingFeedClient
from app.opportunities.schemas import FeedItem

FEED = "sourcing:signals"
LOOKBACK = timedelta(minutes=15)
PAGE_SIZE = 200
# A run stops here and the next one carries on: bounds one run's work.
MAX_PAGES = 50


async def ingest(sessions: SessionFactory, client: SourcingFeedClient) -> list[UUID]:
    """The ids of opportunities seen for the first time."""
    async with sessions() as db:
        position = await repository.feed_position(db, name=FEED)
    since = position - LOOKBACK if position else None
    cursor: str | None = None
    new: list[UUID] = []
    for _ in range(MAX_PAGES):
        page = await client.page(limit=PAGE_SIZE, since=since, cursor=cursor)
        if not page.items:
            break
        async with sessions() as db:
            new += await repository.upsert(db, [_row(item) for item in page.items])
            newest = max(item.created_at for item in page.items)
            await repository.advance_feed(db, name=FEED, to=newest)
            await db.commit()
        if len(page.items) < PAGE_SIZE or not page.next_cursor:
            break
        cursor, since = page.next_cursor, None
    return new


def _row(item: FeedItem) -> dict[str, Any]:
    return {
        "signal_id": item.signal_id,
        "domain": item.domain,
        "signal_type": item.signal_type,
        "provider": item.provider,
        "claim_source": item.claim_source,
        "title": item.title,
        "url": item.url,
        "excerpt": item.excerpt,
        "event_start": item.event_date.start if item.event_date else None,
        "is_current": item.is_current,
        "observed_at": item.created_at,
    }
