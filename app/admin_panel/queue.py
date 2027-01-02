"""The worker's Redis, opened per admin request: nothing else in the API
process needs Redis, so the service still starts and serves without it."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import replace

from arq import ArqRedis, create_pool
from arq.connections import RedisSettings
from redis.exceptions import RedisError

from app.core.errors import AppError
from app.core.settings import settings


def _unavailable() -> AppError:
    return AppError("queue_unavailable", "The job queue could not be reached.", status_code=503)


async def get_redis() -> AsyncIterator[ArqRedis]:
    # No retries: answer before the caller's own timeout.
    redis_settings = replace(RedisSettings.from_dsn(settings.redis_url), conn_retries=0)
    try:
        pool = await create_pool(redis_settings)
    except (RedisError, OSError, TimeoutError):
        raise _unavailable() from None
    try:
        yield pool
    except RedisError:
        raise _unavailable() from None
    finally:
        await pool.aclose()
