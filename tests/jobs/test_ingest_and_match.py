"""The cron that ties ingest and matching together (app/jobs/), with real
signed tokens and a scripted sourcing."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
from pydantic import SecretStr
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import select

from app.core.security.service_tokens import generate_keypair
from app.core.settings import settings
from app.jobs import ingest_and_match as job
from app.jobs import last_build
from app.jobs.worker import WorkerSettings
from app.matching import service as matching
from app.matching.models import Match
from app.opportunities.client import SourcingFeedClient
from tests.support.factories import opportunity, opted_in, savepoint_sessions, store
from tests.support.fake_redis import FakeRedis
from tests.support.fake_sourcing import BASE, FakeFeed, feed_item


async def matches_of(db, user_id) -> list[Match]:  # type: ignore[no-untyped-def]
    rows = await db.execute(select(Match).where(Match.user_id == user_id))
    return list(rows.scalars())


async def test_the_job_does_nothing_while_matching_is_off():
    assert await job.ingest_and_match({}) == {"enabled": False}


@pytest.fixture
def enabled(monkeypatch, db_session):
    key_id, private_key, _ = generate_keypair()
    monkeypatch.setattr(settings, "opportunity_matching_enabled", True)
    monkeypatch.setattr(settings, "sourcing_base_url", BASE)
    monkeypatch.setattr(settings, "service_token_key_id", key_id)
    monkeypatch.setattr(settings, "service_token_private_key", SecretStr(private_key))
    monkeypatch.setattr(job, "_sessions", savepoint_sessions(db_session))


def install(monkeypatch, feed: FakeFeed) -> None:
    def build(base_url, tokens, **kwargs):  # type: ignore[no-untyped-def]
        return SourcingFeedClient(
            base_url, tokens, http=httpx.AsyncClient(transport=httpx.MockTransport(feed))
        )

    monkeypatch.setattr(job, "SourcingFeedClient", build)


async def test_the_job_reads_the_feed_and_matches_opted_in_users(db_session, monkeypatch, enabled):
    user = await opted_in(db_session)
    await matching.backfill(savepoint_sessions(db_session))  # nothing yet to backfill
    install(monkeypatch, FakeFeed([feed_item(datetime.now(UTC))], signed=True))

    report = await job.ingest_and_match({})

    assert (report["ingested"], report["matched"]) == (1, 1)
    assert len(await matches_of(db_session, user)) == 1


async def test_a_feed_failure_still_backfills_new_profiles(db_session, monkeypatch, enabled):
    await store(db_session, opportunity())
    user = await opted_in(db_session)
    install(monkeypatch, FakeFeed(503, signed=True))

    report = await job.ingest_and_match({})

    assert report["feed_error"] == "status 503"
    assert report["backfilled"] == 1
    assert len(await matches_of(db_session, user)) == 1


def test_the_worker_runs_ingest_and_match_every_ten_minutes_one_at_a_time():
    (cron,) = WorkerSettings.cron_jobs
    assert cron.coroutine.__wrapped__ is job.ingest_and_match
    assert cron.minute == {0, 10, 20, 30, 40, 50}
    assert (cron.unique, cron.job_id, cron.run_at_startup) == (True, None, False)
    assert WorkerSettings.queue_name not in ("", "arq:queue")


async def test_each_build_notes_how_it_ended(monkeypatch):
    redis = FakeRedis()
    await job.ingest_and_match({"redis": redis, "job_try": 1})
    done = await last_build.load(redis)
    assert done is not None
    assert (done.success, done.report) == (True, {"enabled": False})

    async def fail() -> dict[str, object]:
        raise ValueError("a user's data")

    monkeypatch.setattr(job, "_build", fail)
    with pytest.raises(ValueError):
        await job.ingest_and_match({"redis": redis, "job_try": 2})
    failed = await last_build.load(redis)
    assert failed is not None
    assert (failed.success, failed.error, failed.job_try) == (False, "ValueError", 2)
    assert "data" not in failed.model_dump_json()


async def test_a_note_that_cannot_be_kept_does_not_fail_the_build():
    class Down(FakeRedis):
        async def set(self, key, value, ex=None):  # type: ignore[no-untyped-def]
            raise RedisConnectionError("down")

    assert await job.ingest_and_match({"redis": Down()}) == {"enabled": False}
