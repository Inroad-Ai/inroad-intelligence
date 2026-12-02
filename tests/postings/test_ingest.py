"""Reading sourcing's jobs feed into postings (app/postings/service.py)
against real Postgres and a scripted sourcing."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.opportunities.models import FeedCursor
from app.postings.models import Posting
from app.postings.service import FEED, LOOKBACK, ingest
from tests.support.factories import savepoint_sessions
from tests.support.fake_sourcing import FakeJobs, job_item


async def count(db, model) -> int:  # type: ignore[no-untyped-def]
    return int(await db.scalar(select(func.count()).select_from(model)))


async def test_ingest_stores_every_page_and_remembers_how_far_it_read(db_session, monkeypatch):
    monkeypatch.setattr("app.postings.service.PAGE_SIZE", 2)
    t0 = datetime(2026, 11, 2, 12, tzinfo=UTC)
    feed = FakeJobs(
        [job_item(t0), job_item(t0 + timedelta(minutes=1))],
        [job_item(t0 + timedelta(minutes=2))],
    )
    before = await count(db_session, Posting)

    new = await ingest(savepoint_sessions(db_session), feed.client())

    assert len(new) == 3
    assert await count(db_session, Posting) == before + 3
    assert feed.params[0] == {"limit": "2"}
    position = await db_session.scalar(
        select(FeedCursor.position_at).where(FeedCursor.name == FEED)
    )
    assert position == t0 + timedelta(minutes=2)


async def test_the_description_and_place_are_stored(db_session):
    t0 = datetime(2026, 11, 2, 12, tzinfo=UTC)
    item = job_item(t0, title="Platform Engineer", country="GB")
    sessions = savepoint_sessions(db_session)

    await ingest(sessions, FakeJobs([item]).client())

    stored = await db_session.get(Posting, uuid.UUID(item["job_id"]))
    assert stored is not None
    assert stored.title == "Platform Engineer"
    assert stored.description == "We use Python, Django and Postgres."
    assert stored.locations == ["Remote"]
    assert stored.workplace_type == "remote"
    assert stored.country == "GB"


async def test_the_next_run_rereads_a_lookback_and_adds_nothing_twice(db_session):
    t0 = datetime(2026, 11, 2, 12, tzinfo=UTC)
    first = job_item(t0)
    sessions = savepoint_sessions(db_session)
    await ingest(sessions, FakeJobs([first]).client())

    again = FakeJobs([first, job_item(t0 + timedelta(minutes=1))])
    new = await ingest(sessions, again.client())

    assert len(new) == 1
    assert again.params[0]["since"] == (t0 - LOOKBACK).isoformat()


async def test_a_reread_posting_takes_the_feeds_revised_fields(db_session):
    t0 = datetime(2026, 11, 2, 12, tzinfo=UTC)
    item = job_item(t0)
    job_id = uuid.UUID(item["job_id"])
    sessions = savepoint_sessions(db_session)
    await ingest(sessions, FakeJobs([item]).client())
    ingested_at = await db_session.scalar(
        select(Posting.ingested_at).where(Posting.job_id == job_id)
    )
    revised = {
        **item,
        "title": "Staff Backend Engineer",
        "description": "Now Go and Kubernetes.",
        "last_seen_at": (t0 + timedelta(days=1)).isoformat(),
    }

    new = await ingest(sessions, FakeJobs([revised]).client())

    assert new == []  # the same job revised, not a second one
    stored = await db_session.get(Posting, job_id)
    assert stored is not None
    assert stored.title == "Staff Backend Engineer"
    assert stored.description == "Now Go and Kubernetes."
    assert stored.last_seen_at == t0 + timedelta(days=1)
    assert stored.ingested_at == ingested_at  # this service's own, untouched


async def test_a_feed_error_raises_rather_than_storing_a_partial_page(db_session):
    from app.postings.client import SourcingJobsError

    sessions = savepoint_sessions(db_session)
    before = await count(db_session, Posting)

    try:
        await ingest(sessions, FakeJobs(503).client())
    except SourcingJobsError as exc:
        assert "503" in str(exc)
    else:
        raise AssertionError("expected SourcingJobsError")

    assert await count(db_session, Posting) == before
