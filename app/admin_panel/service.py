"""The feed build as the admin panel sees it: its queue, its last run, what it
stored, and a rebuild that can never run beside the cron's."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from arq import ArqRedis
from arq.constants import (
    health_check_key_suffix,
    in_progress_key_prefix,
    job_key_prefix,
    result_key_prefix,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin_panel import repository
from app.admin_panel.schemas import (
    CountsOut,
    CursorOut,
    FeedOut,
    JobRunOut,
    JobsOut,
    JobState,
    JobSummaryOut,
    QueueOut,
    SignalTypeOut,
    StatusOut,
)
from app.core.logging import SERVICE_NAME
from app.core.settings import settings
from app.jobs import last_build
from app.jobs.ingest_and_match import JOB_ID, cron_job

FUNCTION = "ingest_and_match"
# The build has no run table, so its runs have no id of their own.
_NO_ID = UUID(int=0)


async def _job_state(redis: ArqRedis) -> JobState:
    # Scheduled ticks use unique ids; the ownership lease covers manual and cron builds.
    if await redis.exists(
        f"scheduled:inroad-intelligence:{settings.arq_queue_name}:cron:ingest_and_match:lock"
    ):
        return "running"
    # The job key lives until the job ends. arq keeps a cron's in-progress key
    # for a minute longer, so that key alone does not mean running.
    if not await redis.exists(f"{job_key_prefix}{JOB_ID}"):
        return "idle"
    if await redis.exists(f"{in_progress_key_prefix}{JOB_ID}"):
        return "running"
    return "queued"


async def status(redis: ArqRedis) -> StatusOut:
    queue = settings.arq_queue_name
    running = await _job_state(redis) == "running"
    # arq leaves a running job in the queue set; it is not waiting.
    waiting = [
        score
        for job_id, score in await redis.zrange(queue, 0, -1, withscores=True)
        if not (running and job_id == JOB_ID.encode())
    ]
    now_ms = datetime.now(UTC).timestamp() * 1000
    return StatusOut(
        service=SERVICE_NAME,
        queues=[
            QueueOut(
                service=SERVICE_NAME,
                queue=queue,
                waiting=len(waiting),
                oldest_waiting_seconds=max((now_ms - waiting[0]) / 1000, 0) if waiting else None,
                in_progress=int(running),
                worker_heartbeat=bool(await redis.exists(f"{queue}{health_check_key_suffix}")),
            )
        ],
    )


async def feed(db: AsyncSession, redis: ArqRedis) -> FeedOut:
    return FeedOut(
        checked_at=datetime.now(UTC),
        matching_enabled=settings.opportunity_matching_enabled,
        job_id=JOB_ID,
        job_state=await _job_state(redis),
        last_build=await last_build.load(redis),
        counts=CountsOut.model_validate(await repository.counts(db)),
        cursors=[CursorOut.model_validate(row) for row in await repository.cursors(db)],
        by_signal_type=[
            SignalTypeOut.model_validate(row) for row in await repository.by_signal_type(db)
        ],
    )


async def jobs(redis: ArqRedis) -> JobsOut:
    build = await last_build.load(redis)
    summary = JobSummaryOut(
        service=SERVICE_NAME,
        function=FUNCTION,
        is_cron=True,
        runs=0,
        failed=0,
        last_started_at=None,
        last_status=None,
        last_success_at=None,
        last_error=None,
    )
    if build is None:
        return JobsOut(jobs=[summary], recent=[])
    run = JobRunOut(
        id=_NO_ID,
        service=SERVICE_NAME,
        function=FUNCTION,
        job_id=JOB_ID,
        job_try=build.job_try,
        is_cron=True,
        status="succeeded" if build.success else "failed",
        enqueued_at=None,
        started_at=build.started_at,
        finished_at=build.finished_at,
        duration_ms=int((build.finished_at - build.started_at).total_seconds() * 1000),
        error=build.error,
        summary=build.report,
    )
    summary.runs = 1
    summary.failed = int(not build.success)
    summary.last_started_at = build.started_at
    summary.last_status = run.status
    summary.last_success_at = build.finished_at if build.success else None
    summary.last_error = build.error
    return JobsOut(jobs=[summary], recent=[run])


async def rebuild(redis: ArqRedis) -> Literal["queued", "already_running"]:
    if await _job_state(redis) != "idle":
        return "already_running"
    # arq keeps the result of a job it gave up on for an hour, and refuses the
    # same id until then. Clear it so the build can queue.
    await redis.delete(f"{result_key_prefix}{JOB_ID}")
    # Manual requests keep one queue id to coalesce repeated clicks. The
    # scheduled coroutine also takes the shared ownership lease, so it cannot
    # overlap a scheduled tick whose id includes its due timestamp.
    job = await redis.enqueue_job(
        cron_job().name, _job_id=JOB_ID, _queue_name=settings.arq_queue_name
    )
    return "queued" if job is not None else "already_running"
