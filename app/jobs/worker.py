"""arq worker entrypoint: `arq app.jobs.worker.WorkerSettings`. Its own
process, not started by the API, so it configures its own logging."""

from __future__ import annotations

from typing import Any

from arq.connections import RedisSettings

from app.core.logging import configure_logging
from app.core.settings import settings
from app.jobs.ingest_and_match import cron_job, ingest_and_match


async def _on_startup(ctx: dict[str, Any]) -> None:
    configure_logging()


class WorkerSettings:
    functions = [ingest_and_match]
    cron_jobs = [cron_job()]
    on_startup = _on_startup
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    queue_name = settings.arq_queue_name
    # arq's default is an hour, so a dead worker would look alive that long.
    health_check_interval = 60
