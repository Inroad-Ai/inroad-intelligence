"""How the latest feed build ended, kept in Redis for the admin panel. arq
keeps no result for a cron, and a kept one would block the next run."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from arq import ArqRedis
from pydantic import BaseModel, ValidationError
from redis.exceptions import RedisError

from app.core.logging import exception_fields

logger = logging.getLogger(__name__)

KEY = "intel:last-build"
KEEP = timedelta(days=30)


class LastBuild(BaseModel):
    success: bool
    started_at: datetime
    finished_at: datetime
    job_try: int = 1
    # The job's own counts and flags.
    report: dict[str, Any] = {}
    # The exception's class only: its message can hold data.
    error: str | None = None


async def save(redis: ArqRedis, build: LastBuild) -> None:
    """Best effort: a build never fails because this note could not be kept."""
    try:
        await redis.set(KEY, build.model_dump_json(), ex=KEEP)
    except RedisError as exc:
        logger.warning("intel.last_build_not_saved", extra={"extra_fields": exception_fields(exc)})


async def load(redis: ArqRedis) -> LastBuild | None:
    raw = await redis.get(KEY)
    if raw is None:
        return None
    try:
        return LastBuild.model_validate_json(raw)
    except ValidationError:
        logger.warning("intel.last_build_unreadable")
        return None
