"""Runs a catalog query for one user: search the stored opportunities, keep
what the filters match, rank it for the user, one result per company. A read:
nothing is stored and nothing is fetched."""

from __future__ import annotations

import logging
from collections import Counter
from datetime import timedelta
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_clock
from app.core.errors import AppError
from app.matching.scoring import ProfileSnapshot
from app.opportunities import repository as opportunities_repository
from app.opportunities.models import Opportunity
from app.profiles import repository as profiles_repository
from app.profiles import service as profiles_service
from app.queries import filters
from app.queries.constants import CANDIDATE_CAP
from app.queries.schemas import QueryIn, QueryResults, ResultOut
from app.queries.scoring import QueryScore, score
from app.queries.source_client import SourceDomains, SourceDomainsError, VisaDomains
from app.ratings import service as ratings_service

logger = logging.getLogger(__name__)

_SOURCE_DOWN = AppError(
    "source_unavailable",
    "The register data for this query is unavailable right now",
    status_code=503,
)


async def _cache(
    db: AsyncSession, user_id: UUID, profile: ProfileSnapshot, stored: ProfileSnapshot | None
) -> None:
    """A failed save never fails the query."""
    try:
        await profiles_service.cache_profile(db, user_id=user_id, snapshot=profile, stored=stored)
    except SQLAlchemyError as exc:
        await db.rollback()
        logger.warning(
            "queries.profile_cache_failed", extra={"extra_fields": {"error": type(exc).__name__}}
        )


async def run(
    db: AsyncSession,
    body: QueryIn,
    source_domains: SourceDomains | None = None,
    visa_domains: VisaDomains | None = None,
) -> QueryResults:
    try:
        spec = filters.parse(body.filters)
    except filters.FilterError as exc:
        raise AppError(
            "invalid_filter",
            "A filter value is not usable",
            status_code=422,
            details={"key": str(exc)},
        ) from exc
    now = await db_clock(db)
    named: set[str] | None = None
    if spec.sources:
        if source_domains is None:
            raise _SOURCE_DOWN
        try:
            named = await source_domains(spec.sources, spec.days)
        except SourceDomainsError as exc:
            logger.warning(
                "queries.source_unavailable", extra={"extra_fields": {"reason": str(exc)}}
            )
            raise _SOURCE_DOWN from None
    if spec.visa_registers:
        if visa_domains is None:
            raise _SOURCE_DOWN
        try:
            listed = await visa_domains(spec.visa_registers)
        except SourceDomainsError as exc:
            logger.warning(
                "queries.source_unavailable", extra={"extra_fields": {"reason": str(exc)}}
            )
            raise _SOURCE_DOWN from None
        named = listed if named is None else named & listed
    rows = await opportunities_repository.search(
        db,
        since=now - timedelta(days=spec.days),
        signal_types=spec.signal_types,
        keyword_groups=spec.keyword_groups,
        type_terms=spec.type_terms,
        limit=CANDIDATE_CAP + 1,
    )
    truncated = len(rows) > CANDIDATE_CAP
    matched = [
        r for r in rows[:CANDIDATE_CAP] if filters.matches(spec, r.signal_type, r.title, r.excerpt)
    ]
    if named is not None:
        matched = [r for r in matched if r.domain.lower() in named]
    counts = Counter(r.domain for r in matched)

    row = await profiles_repository.get(db, user_id=body.user_id)
    stored = profiles_repository.snapshot_of(row) if row is not None else None
    profile = profiles_service.snapshot_from(body.profile) if body.profile else stored
    preferences = await ratings_service.learned(db, user_id=body.user_id)

    best: dict[str, tuple[QueryScore, Opportunity]] = {}
    for opportunity in matched:
        if counts[opportunity.domain] < spec.threshold:
            continue
        ranked = score(
            opportunities_repository.text_of(opportunity),
            age_days=(now - opportunity.observed_at).days,
            profile=profile,
            preferences=preferences,
        )
        if ranked is None:
            continue
        kept = best.get(opportunity.domain)
        if kept is None or ranked.score > kept[0].score:
            best[opportunity.domain] = (ranked, opportunity)

    # Best first; between equals, the newer signal, then the domain.
    ordered = sorted(
        best.values(),
        key=lambda pair: (-pair[0].score, -pair[1].observed_at.timestamp(), pair[1].domain),
    )[: body.limit]
    if body.profile and profile is not None:
        await _cache(db, body.user_id, profile, stored)
    return QueryResults(
        personalized=profile is not None,
        applied_filters=spec.applied,
        ignored_filters=list(spec.ignored),
        matched=len(best),
        truncated=truncated,
        items=[
            ResultOut(
                domain=o.domain,
                signal_id=o.signal_id,
                signal_type=o.signal_type,
                title=o.title,
                url=o.url,
                excerpt=o.excerpt,
                event_start=o.event_start,
                observed_at=o.observed_at,
                score=ranked.score,
                reasons=list(ranked.reasons),
                signal_count=counts[o.domain],
            )
            for ranked, o in ordered
        ],
    )
