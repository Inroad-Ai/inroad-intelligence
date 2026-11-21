"""The arq cron that reads inroad-sourcing's signal feed and turns it into
matches (inroad-docs opportunity-feed.md section 5). Every 10 minutes; does
nothing unless OPPORTUNITY_MATCHING_ENABLED. One run at a time: its fixed
job id keeps arq from queueing a second while one is queued or running, and
everything it writes is safe to repeat."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from arq import cron
from arq.cron import CronJob

from app.core.database import SessionFactory, async_session_factory
from app.core.logging import exception_fields
from app.core.security.service_tokens import ServiceTokenSigner
from app.core.settings import settings
from app.matching import service as matching
from app.opportunities.client import SourcingFeedClient, SourcingFeedError
from app.opportunities.service import ingest

logger = logging.getLogger(__name__)

JOB_ID = "intel-ingest-and-match"
INTERVAL_MINUTES = 10
JOB_TIMEOUT = timedelta(minutes=8)


_sessions: SessionFactory = async_session_factory


async def ingest_and_match(ctx: dict[str, Any]) -> dict[str, Any]:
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
        # Everything not yet scored: this run's new opportunities and any a
        # failed run left behind.
        report["matched"] = await matching.match_pending(_sessions)
    except SourcingFeedError as exc:
        # No matching this run; what is waiting is scored by the next run
        # that reads the feed. Profiles still get their backfill below.
        report["feed_error"] = str(exc)
    finally:
        await client.aclose()
    try:
        report["backfilled"] = await matching.backfill(_sessions)
    except Exception as exc:  # noqa: BLE001 - logged safely; the next run retries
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
