"""Which stored opportunities a new profile is scored against
(app/opportunities/repository.py recent_current), against real Postgres."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from app.matching.constants import BACKFILL_WINDOW
from app.opportunities import repository
from tests.support.factories import opportunity, store

PAKISTAN = timezone(timedelta(hours=5))


async def offered(db, ids, now: datetime) -> set:  # type: ignore[no-untyped-def]
    rows = await repository.recent_current(db, since=now - BACKFILL_WINDOW)
    return {row.signal_id for row in rows} & set(ids)


@pytest.mark.parametrize(
    ("now", "kept"),
    [
        (datetime(2026, 12, 16, 12, tzinfo=UTC), True),
        (datetime(2026, 12, 16, 23, 59, tzinfo=UTC), True),
        # 04:00 on the 17th in Pakistan is still the 16th in UTC.
        (datetime(2026, 12, 17, 4, tzinfo=PAKISTAN), True),
        (datetime(2026, 12, 17, 0, 0, tzinfo=UTC), False),
        (datetime(2027, 1, 15, 12, tzinfo=UTC), False),
    ],
)
async def test_an_event_counts_until_its_window_closes_by_the_utc_day(db_session, now, kept):
    # An HN thread of November 2026: sourcing calls it current through 16 December.
    ids = await store(db_session, opportunity(event_start=date(2026, 11, 1)))
    assert bool(await offered(db_session, ids, now)) is kept


async def test_when_it_was_read_does_not_make_an_old_event_recent(db_session):
    now = datetime(2026, 11, 19, 12, tzinfo=UTC)
    ids = await store(
        db_session,
        opportunity(event_start=date(2026, 9, 23), observed_at=now - timedelta(days=2)),
    )
    assert await offered(db_session, ids, now) == set()


async def test_sourcings_verdict_at_read_time_still_gates(db_session):
    now = datetime(2026, 11, 19, 12, tzinfo=UTC)
    ids = await store(db_session, opportunity(event_start=date(2026, 11, 1), is_current=False))
    assert await offered(db_session, ids, now) == set()
