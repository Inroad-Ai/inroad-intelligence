"""Turns opportunities into matches for opted-in users, within the caps
(inroad-docs docs/architecture/services/intelligence.md): at most DAILY_CAP a user per
UTC day, best first; one per (user, company) per COMPANY_COOLDOWN; never a
company the user dismissed; never the same opportunity twice. Also serves
the matches and takes feedback for inroad-api."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import pagination
from app.core.database import SessionFactory, db_clock
from app.core.errors import AppError
from app.matching import repository
from app.matching.constants import BACKFILL_WINDOW, COMPANY_COOLDOWN, DAILY_CAP, MAX_EVIDENCE
from app.matching.intent import MAX_AGE_DAYS, NO_INTENT, Evidence, intent
from app.matching.schemas import FeedbackIn, MatchOut, MatchPage
from app.matching.scoring import MatchScore, score, with_intent
from app.opportunities import repository as opportunities_repository
from app.opportunities.models import Opportunity
from app.profiles import repository as profiles_repository
from app.profiles.models import Profile


async def match_new(sessions: SessionFactory, signal_ids: Sequence[UUID]) -> int:
    """Scores newly read opportunities against every opted-in user."""
    if not signal_ids:
        return 0
    async with sessions() as db:
        now = await db_clock(db)
        opportunities = await opportunities_repository.by_ids(db, signal_ids)
        fresh = [o for o in opportunities if o.is_current]
        matched = 0
        for profile in await profiles_repository.all_profiles(db):
            matched += await _match_user(db, profile, fresh, now)
        await db.commit()
    return matched


async def backfill(sessions: SessionFactory) -> int:
    """Scores new or changed profiles against recent current opportunities,
    so turning alerts on is not silent until the next post."""
    async with sessions() as db:
        now = await db_clock(db)
        recent = await opportunities_repository.recent_current(db, since=now - BACKFILL_WINDOW)
        matched = 0
        for profile in await profiles_repository.needing_backfill(db):
            matched += await _match_user(db, profile, recent, now)
            await profiles_repository.mark_matched(db, user_id=profile.user_id, at=now)
        await db.commit()
    return matched


async def rebuild_for_user(db: AsyncSession, *, user_id: UUID) -> bool:
    """Replace one user's derived feed with a fresh score of current opportunities.

    This deliberately stays in the intelligence service: the API can request a
    rebuild but never reads or writes profile snapshots or match rows itself.
    """
    profile = await db.get(Profile, user_id)
    if profile is None:
        return False
    now = await db_clock(db)
    await repository.delete_for_user(db, user_id=user_id)
    recent = await opportunities_repository.recent_current(db, since=now - BACKFILL_WINDOW)
    await _match_user(db, profile, recent, now)
    await profiles_repository.mark_matched(db, user_id=user_id, at=now)
    await db.commit()
    return True


async def list_matches(db: AsyncSession, *, cursor: str | None, limit: int) -> MatchPage:
    after = pagination.decode(cursor) if cursor else None
    rows = await repository.page(db, after=after, limit=limit)
    next_cursor = (
        pagination.encode(rows[-1]["created_at"], rows[-1]["match_id"]) if rows else cursor
    )
    return MatchPage(items=[MatchOut.model_validate(row) for row in rows], next_cursor=next_cursor)


async def record_feedback(db: AsyncSession, body: FeedbackIn) -> None:
    if not await repository.belongs_to(db, match_id=body.match_id, user_id=body.user_id):
        raise AppError("match_not_found", "Match not found", status_code=404)
    await repository.record_feedback(
        db, user_id=body.user_id, match_id=body.match_id, action=body.action
    )
    await db.commit()


async def _match_user(
    db: AsyncSession, profile: Profile, opportunities: Sequence[Opportunity], now: datetime
) -> int:
    user_id = profile.user_id
    room = DAILY_CAP - await repository.count_since(db, user_id=user_id, since=_day_start(now))
    if room <= 0 or not opportunities:
        return 0
    already = await repository.matched_signals(db, user_id=user_id)
    blocked = await repository.dismissed_domains(db, user_id=user_id)
    blocked |= await repository.domains_since(db, user_id=user_id, since=now - COMPANY_COOLDOWN)

    snapshot = profiles_repository.snapshot_of(profile)
    candidates: list[tuple[MatchScore, Opportunity]] = []
    for opportunity in opportunities:
        if opportunity.signal_id in already or opportunity.domain in blocked:
            continue
        match = score(opportunities_repository.text_of(opportunity), snapshot)
        if match is not None:
            candidates.append((match, opportunity))
    evidence = await _evidence_by_domain(db, {o.domain for _, o in candidates}, now)
    intents = {domain: intent(_facts(rows), today=now.date()) for domain, rows in evidence.items()}
    ranked = [(with_intent(match, intents.get(o.domain, NO_INTENT)), o) for match, o in candidates]
    # Best first; between equals, the newer opportunity.
    ranked.sort(key=lambda pair: (-pair[0].score, -pair[1].observed_at.timestamp()))

    added = 0
    for match, opportunity in ranked:
        if added == room:
            break
        if opportunity.domain in blocked:
            continue
        stored = await repository.add(
            db,
            user_id=user_id,
            signal_id=opportunity.signal_id,
            domain=opportunity.domain,
            match=match,
            intent=intents.get(opportunity.domain, NO_INTENT).value,
            evidence=[
                _evidence_row(o) for o in evidence.get(opportunity.domain, [])[:MAX_EVIDENCE]
            ],
        )
        if stored is not None:
            added += 1
            blocked.add(opportunity.domain)
    return added


async def _evidence_by_domain(
    db: AsyncSession, domains: set[str], now: datetime
) -> dict[str, list[Opportunity]]:
    rows = await opportunities_repository.for_domains(
        db, domains, since=now - timedelta(days=MAX_AGE_DAYS)
    )
    grouped: dict[str, list[Opportunity]] = {}
    for row in rows:
        grouped.setdefault(row.domain, []).append(row)
    for items in grouped.values():
        items.sort(key=_happened_on, reverse=True)
    return grouped


def _happened_on(row: Opportunity) -> date:
    return row.event_start or row.observed_at.date()


def _facts(rows: list[Opportunity]) -> list[Evidence]:
    return [Evidence(signal_type=row.signal_type, happened_on=_happened_on(row)) for row in rows]


def _evidence_row(row: Opportunity) -> dict[str, Any]:
    return {
        "signal_id": str(row.signal_id),
        "signal_type": row.signal_type,
        "title": row.title,
        "url": row.url,
        "happened_on": _happened_on(row).isoformat(),
    }


def _day_start(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)
