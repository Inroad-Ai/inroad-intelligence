"""Reading sourcing's signal feed into opportunities (app/opportunities/
service.py) against real Postgres and a scripted sourcing."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.opportunities.models import FeedCursor, Opportunity
from app.opportunities.service import FEED, LOOKBACK, ingest
from tests.support.factories import savepoint_sessions
from tests.support.fake_sourcing import FakeFeed, feed_item


async def count(db, model) -> int:  # type: ignore[no-untyped-def]
    return int(await db.scalar(select(func.count()).select_from(model)))


async def test_ingest_stores_every_page_and_remembers_how_far_it_read(db_session, monkeypatch):
    monkeypatch.setattr("app.opportunities.service.PAGE_SIZE", 2)
    t0 = datetime(2026, 10, 2, 12, tzinfo=UTC)
    feed = FakeFeed(
        [feed_item(t0), feed_item(t0 + timedelta(minutes=1))],
        [feed_item(t0 + timedelta(minutes=2))],
    )
    before = await count(db_session, Opportunity)

    new = await ingest(savepoint_sessions(db_session), feed.client())

    assert len(new) == 3
    assert await count(db_session, Opportunity) == before + 3
    assert feed.params[0] == {"limit": "2"}  # nothing read before: from the start
    assert feed.params[1] == {"limit": "2", "cursor": "cursor-1"}
    position = await db_session.scalar(
        select(FeedCursor.position_at).where(FeedCursor.name == FEED)
    )
    assert position == t0 + timedelta(minutes=2)


async def test_the_next_run_rereads_a_lookback_and_adds_nothing_twice(db_session):
    t0 = datetime(2026, 10, 2, 12, tzinfo=UTC)
    first = feed_item(t0)
    sessions = savepoint_sessions(db_session)
    await ingest(sessions, FakeFeed([first]).client())

    again = FakeFeed([first, feed_item(t0 + timedelta(minutes=1), is_current=False)])
    new = await ingest(sessions, again.client())

    assert len(new) == 1  # only the one it had not seen
    assert again.params[0]["since"] == (t0 - LOOKBACK).isoformat()


async def test_a_reread_item_updates_whether_it_is_current(db_session):
    t0 = datetime(2026, 10, 2, 12, tzinfo=UTC)
    item = feed_item(t0)
    sessions = savepoint_sessions(db_session)
    await ingest(sessions, FakeFeed([item]).client())
    await ingest(sessions, FakeFeed([{**item, "is_current": False}]).client())
    stored = await db_session.get(Opportunity, uuid.UUID(item["signal_id"]))
    assert stored is not None and stored.is_current is False
