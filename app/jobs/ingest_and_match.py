"""The arq cron that reads inroad-sourcing's signal feed and turns it into
matches (inroad-docs docs/architecture/services/intelligence.md). Every 10 minutes; does
nothing unless OPPORTUNITY_MATCHING_ENABLED. One run at a time: its fixed
job id keeps arq from queueing a second while one is queued or running, and
everything it writes is safe to repeat."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from arq import cron
from arq.cron import CronJob

from app.core.database import SessionFactory, async_session_factory
from app.core.logging import exception_fields
from app.core.security.service_tokens import ServiceTokenSigner
from app.core.settings import settings
from app.jobs import last_build
from app.matching import service as matching
from app.opportunities.client import SourcingFeedClient, SourcingFeedError
from app.opportunities.service import ingest

logger = logging.getLogger(__name__)

JOB_ID = "intel-ingest-and-match"
INTERVAL_MINUTES = 10
JOB_TIMEOUT = timedelta(minutes=8)


_sessions: SessionFactory = async_session_factory


async def ingest_and_match(ctx: dict[str, Any]) -> dict[str, Any]:
    """Runs one build and notes how it ended for the admin panel."""
    started_at = datetime.now(UTC)
    report: dict[str, Any] = {}
    error: str | None = None
    try:
        report = await _build()
        return report
    except (Exception, asyncio.CancelledError) as exc:  # cancelled: timeout or shutdown
        error = type(exc).__name__
        raise
    finally:
        if "redis" in ctx:
            await last_build.save(
                ctx["redis"],
                last_build.LastBuild(
                    success=error is None,
                    started_at=started_at,
                    finished_at=datetime.now(UTC),
                    job_try=ctx.get("job_try", 1),
                    report=report,
                    error=error,
                ),
            )


async def _build() -> dict[str, Any]:
    if not settings.opportunity_matching_enabled:
        logger.info("intel.matching_disabled")
        return {"enabled": False}
    report: dict[str, Any] = {"enabled": True, "ingested": 0, "matched": 0, "backfilled": 0}
    client = SourcingFeedClient(
        settings.sourcing_base_url,
        ServiceTokenSigner.from_settings(),
        timeout_seconds=settings.sourcing_timeout_seconds,
    )
    try:
        new = await ingest(_sessions, client)
        report["ingested"] = len(new)
        report["matched"] = await matching.match_new(_sessions, new)
    except SourcingFeedError as exc:
        # Nothing new this run; profiles still get their backfill below.
        report["feed_error"] = str(exc)
    finally:
        await client.aclose()
    try:
        report["backfilled"] = await matching.backfill(_sessions)
    except Exception as exc:  # noqa: BLE001 - logged safely; the next run retries
        report["backfill_error"] = type(exc).__name__
        logger.error("intel.backfill_failed", extra={"extra_fields": exception_fields(exc)})
    logger.info("intel.ingest_and_match", extra={"extra_fields": report})
    return report


def cron_job() -> CronJob:
    return cron(
        ingest_and_match,
        minute=set(range(0, 60, INTERVAL_MINUTES)),
        run_at_startup=False,
        unique=True,
        job_id=JOB_ID,
        timeout=JOB_TIMEOUT,
    )
