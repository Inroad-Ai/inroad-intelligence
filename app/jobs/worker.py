"""arq worker entrypoint: `arq app.jobs.worker.WorkerSettings`. Its own
process, not started by the API, so it configures its own logging."""

from __future__ import annotations

from datetime import UTC
from typing import Any

from arq.connections import RedisSettings

from app.core.logging import configure_logging
from app.core.settings import settings
from app.jobs.ingest_and_match import cron_job, ingest_and_match
from app.jobs.scheduled import ScheduledJob, configure
from app.jobs.scheduled import startup as start_scheduled_recording


async def _on_startup(ctx: dict[str, Any]) -> None:
    configure_logging()
    ctx.update(scheduled_service="inroad-intelligence", scheduled_queue=settings.arq_queue_name)
    await start_scheduled_recording(ctx, WorkerSettings.schedule_catalog)


class WorkerSettings:
    schedule_catalog: list[ScheduledJob]
    functions = [ingest_and_match]
    cron_jobs = [cron_job()]
    on_startup = _on_startup
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    queue_name = settings.arq_queue_name
    # arq's default is an hour, so a dead worker would look alive that long.
    health_check_interval = 60
    timezone = UTC


WorkerSettings.schedule_catalog = configure(
    WorkerSettings.cron_jobs,
    service="inroad-intelligence",
    queue=settings.arq_queue_name,
    settings=settings,
    flags={"ingest_and_match": "opportunity_matching_enabled"},
    descriptions={
        "ingest_and_match": (
            "Build opportunity feed",
            "Read public signals and update opportunity matches.",
        )
    },
)
