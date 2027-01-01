"""/admin/v1: only inroad-admin, each route its own scope, and what each one
answers on the real schema."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.admin_panel import queue
from app.admin_panel.queue import get_redis
from app.core.security.service_auth import get_service_auth
from app.core.security.service_auth_keys import build_binding
from app.core.settings import settings
from app.jobs import last_build
from app.jobs.ingest_and_match import JOB_ID
from app.jobs.worker import WorkerSettings
from app.main import app
from app.matching import repository as matching_repository
from app.matching.constants import HIRING, FeedbackAction
from app.opportunities.models import FeedCursor
from tests.support.factories import matched, opportunity, opted_in, store
from tests.support.fake_redis import FakeRedis
from tests.support.service_tokens import API, Issuer, bearer, trusted

ADMIN = Issuer("inroad-admin", "k-admin")
READ = bearer("admin:read", ADMIN)
WRITE = bearer("admin:write", ADMIN)
ROUTES = [
    ("GET", "/admin/v1/status", "admin:read"),
    ("GET", "/admin/v1/feed", "admin:read"),
    ("GET", "/admin/v1/jobs", "admin:read"),
    ("POST", "/admin/v1/feed/rebuild", "admin:write"),
]
JOB_KEY = f"arq:job:{JOB_ID}"
IN_PROGRESS_KEY = f"arq:in-progress:{JOB_ID}"
RESULT_KEY = f"arq:result:{JOB_ID}"
STARTED = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)


@pytest.fixture
def redis(api_client):
    fake = FakeRedis()
    app.dependency_overrides[get_redis] = lambda: fake
    app.dependency_overrides[get_service_auth] = lambda: build_binding(
        trusted(API.entry(), ADMIN.entry())
    )
    return fake


async def save_build(redis: FakeRedis, **overrides: object) -> None:
    values = {
        "success": True,
        "started_at": STARTED,
        "finished_at": STARTED + timedelta(seconds=90),
        "report": {"enabled": True, "ingested": 4},
    } | overrides
    await last_build.save(redis, last_build.LastBuild.model_validate(values))  # type: ignore[arg-type]


@pytest.mark.parametrize(("method", "path", "scope"), ROUTES)
async def test_only_inroad_admin_with_the_right_scope_gets_in(
    api_client, redis, method, path, scope
):
    async def code(headers: dict[str, str]) -> tuple[int, str]:
        response = await api_client.request(method, path, headers=headers)
        return response.status_code, response.json()["error"]["code"]

    other = "admin:write" if scope == "admin:read" else "admin:read"
    assert await code({"Authorization": ""}) == (401, "invalid_service_token")
    assert await code(bearer(other, ADMIN)) == (403, "insufficient_scope")
    assert await code(bearer(scope, API)) == (403, "caller_not_authorized")
    assert await code(bearer(scope, Issuer("inroad-admin", "k-other"))) == (
        401,
        "invalid_service_token",
    )
    assert redis.enqueued == []

    del api_client.headers["Authorization"]
    assert await code({}) == (401, "missing_service_token")
    allowed = await api_client.request(method, path, headers=bearer(scope, ADMIN))
    assert allowed.status_code == (202 if method == "POST" else 200)


@pytest.mark.parametrize(("method", "path", "scope"), ROUTES)
async def test_without_configured_keys_every_route_is_unavailable(
    api_client, redis, method, path, scope
):
    app.dependency_overrides[get_service_auth] = lambda: None
    response = await api_client.request(method, path, headers=bearer(scope, ADMIN))
    assert response.json()["error"]["code"] == "service_auth_unavailable"


async def test_an_admin_token_opens_no_other_route(api_client, redis):
    response = await api_client.get("/v1/matches", headers=bearer("matches:read", ADMIN))
    assert response.json()["error"]["code"] == "caller_not_authorized"


async def test_feed_counts_what_is_stored(api_client, redis, db_session):
    match_id = await matched(db_session, user := await opted_in(db_session))
    await store(db_session, opportunity(signal_type="funding", is_current=False))
    await matching_repository.record_feedback(
        db_session, user_id=user, match_id=match_id, action=FeedbackAction.SEEN
    )
    db_session.add(FeedCursor(name="signals", position_at=STARTED))
    await db_session.flush()
    await save_build(redis)

    body = (await api_client.get("/admin/v1/feed", headers=READ)).json()

    counts = body["counts"]
    assert (counts["opportunities"], counts["current"]) == (2, 1)
    assert (counts["matches"], counts["profiles"], counts["feedback"]) == (1, 1, 1)
    assert counts["last_match"] and counts["newest_observed"] and counts["last_ingested"]
    assert {row["signal_type"]: row["n"] for row in body["by_signal_type"]} == {
        HIRING: 1,
        "funding": 1,
    }
    assert [row["name"] for row in body["cursors"]] == ["signals"]
    assert (body["job_id"], body["job_state"]) == (JOB_ID, "idle")
    assert body["matching_enabled"] is False
    assert body["last_build"]["report"] == {"enabled": True, "ingested": 4}
    assert str(user) not in str(body)


async def test_feed_on_an_empty_database(api_client, redis):
    body = (await api_client.get("/admin/v1/feed", headers=READ)).json()
    assert body["counts"]["opportunities"] == 0
    assert body["counts"]["last_match"] is None
    assert (body["last_build"], body["cursors"], body["by_signal_type"]) == (None, [], [])


async def test_an_unreadable_last_build_is_none_not_an_error(api_client, redis):
    redis.keys[last_build.KEY] = b"\x80not json"
    response = await api_client.get("/admin/v1/feed", headers=READ)
    assert (response.status_code, response.json()["last_build"]) == (200, None)


async def test_status_does_not_count_the_running_build_as_waiting(api_client, redis):
    name = settings.arq_queue_name
    redis.queues[name] = {JOB_ID.encode(): (datetime.now(UTC).timestamp() - 60) * 1000}
    redis.keys[JOB_KEY] = b"job"

    (queued,) = (await api_client.get("/admin/v1/status", headers=READ)).json()["queues"]
    redis.keys[IN_PROGRESS_KEY] = b"1"
    redis.keys[f"{name}:health-check"] = b"ok"
    (running,) = (await api_client.get("/admin/v1/status", headers=READ)).json()["queues"]

    assert (queued["waiting"], queued["in_progress"]) == (1, 0)
    assert queued["oldest_waiting_seconds"] >= 60
    assert queued["worker_heartbeat"] is False
    assert (running["waiting"], running["in_progress"]) == (0, 1)
    assert running["oldest_waiting_seconds"] is None
    assert running["worker_heartbeat"] is True


async def test_jobs_before_any_build(api_client, redis):
    body = (await api_client.get("/admin/v1/jobs", headers=READ)).json()
    assert body["recent"] == []
    assert (body["jobs"][0]["runs"], body["jobs"][0]["last_status"]) == (0, None)


async def test_jobs_shows_a_failed_build(api_client, redis):
    await save_build(redis, success=False, report={}, error="CancelledError", job_try=2)
    body = (await api_client.get("/admin/v1/jobs", headers=READ)).json()
    (run,), (summary,) = body["recent"], body["jobs"]
    assert (run["status"], run["error"], run["job_try"]) == ("failed", "CancelledError", 2)
    assert run["duration_ms"] == 90_000
    assert (summary["failed"], summary["last_error"]) == (1, "CancelledError")
    assert summary["last_success_at"] is None


async def test_rebuild_queues_what_the_cron_queues(api_client, redis):
    redis.keys[RESULT_KEY] = b"a job arq gave up on"
    response = await api_client.post("/admin/v1/feed/rebuild", headers=WRITE)
    assert (response.status_code, response.json()) == (202, {"state": "queued"})
    (cron,) = WorkerSettings.cron_jobs
    assert redis.enqueued == [(cron.name, cron.job_id, WorkerSettings.queue_name)]

    again = await api_client.post("/admin/v1/feed/rebuild", headers=WRITE)
    assert again.json() == {"state": "already_running"}
    assert len(redis.enqueued) == 1


async def test_rebuild_leaves_a_running_build_alone(api_client, redis):
    redis.keys |= {JOB_KEY: b"job", IN_PROGRESS_KEY: b"1"}
    response = await api_client.post("/admin/v1/feed/rebuild", headers=WRITE)
    assert response.json() == {"state": "already_running"}
    assert redis.enqueued == []


async def test_rebuild_works_just_after_a_cron_run(api_client, redis):
    redis.keys[IN_PROGRESS_KEY] = b"1"  # arq keeps it for a minute after a cron
    response = await api_client.post("/admin/v1/feed/rebuild", headers=WRITE)
    assert response.json() == {"state": "queued"}


@pytest.mark.parametrize("fails_at", ["connect", "read"])
async def test_redis_down_is_a_plain_503(api_client, redis, monkeypatch, fails_at):
    class Broken(FakeRedis):
        async def exists(self, key: str) -> int:
            raise RedisConnectionError("redis://user:secret@host")

        async def aclose(self) -> None: ...

    async def create_pool(_settings: object) -> Broken:
        if fails_at == "connect":
            raise RedisConnectionError("redis://user:secret@host")
        return Broken()

    del app.dependency_overrides[get_redis]
    monkeypatch.setattr(queue, "create_pool", create_pool)
    response = await api_client.get("/admin/v1/status", headers=READ)
    assert (response.status_code, response.json()["error"]["code"]) == (503, "queue_unavailable")
    assert "secret" not in response.text
