"""Runs a catalog query for one user: search the stored opportunities, keep
what the filters match, rank it for the user, one result per company. A read:
nothing is stored and nothing is fetched."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_clock
from app.core.errors import AppError
from app.opportunities import repository as opportunities_repository
from app.opportunities.models import Opportunity
from app.profiles import repository as profiles_repository
from app.queries import filters
from app.queries.constants import CANDIDATE_CAP
from app.queries.schemas import QueryIn, QueryResults, ResultOut
from app.queries.scoring import QueryScore, score
from app.ratings import service as ratings_service


async def run(db: AsyncSession, body: QueryIn) -> QueryResults:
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
    counts = Counter(r.domain for r in matched)

    row = await profiles_repository.get(db, user_id=body.user_id)
    profile = profiles_repository.snapshot_of(row) if row is not None else None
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
