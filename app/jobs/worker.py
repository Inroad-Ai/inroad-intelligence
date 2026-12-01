"""arq worker entrypoint: `arq app.jobs.worker.WorkerSettings`. Its own
process, not started by the API, so it configures its own logging."""

from __future__ import annotations

from functools import wraps
from typing import Any

from arq.connections import RedisSettings

from app.core.logging import configure_logging
from app.core.settings import settings
from app.core.telemetry import capture_exception, init_observability
from app.jobs.ingest_and_match import cron_job, ingest_and_match


def _observe_job(job):
    """Report unhandled job errors without changing ARQ retry semantics."""

    @wraps(job)
    async def observed(ctx: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        try:
            return await job(ctx, *args, **kwargs)
        except Exception as exc:
            capture_exception(exc)
            raise

    return observed


def _observe_cron(job):
    job.coroutine = _observe_job(job.coroutine)
    return job


async def _on_startup(ctx: dict[str, Any]) -> None:
    configure_logging()
    init_observability()


class WorkerSettings:
    functions = [_observe_job(ingest_and_match)]
    cron_jobs = [_observe_cron(cron_job())]
    on_startup = _on_startup
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    queue_name = settings.arq_queue_name
    health_check_interval = 60
