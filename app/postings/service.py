"""Reads inroad-sourcing's jobs feed into `postings`. Each run starts a
lookback before the newest item seen, because a row can commit behind a
reader's position; a re-read replaces what was stored, since a board
revises a job in place and sourcing sees it again on every scan."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionFactory, db_clock
from app.core.errors import AppError
from app.matching.scoring import ProfileSnapshot
from app.opportunities import repository as feed_cursors
from app.postings import gates, repository, scoring, skills
from app.postings.client import SourcingJobsClient
from app.postings.models import Posting
from app.postings.relevance import Relevance
from app.postings.relevance import against as relevance_against
from app.postings.schemas import (
    JobItem,
    NearMissOut,
    OpportunityIn,
    OpportunityOut,
    OpportunityPage,
    RelevanceOut,
)
from app.postings.scoring import Scored
from app.profiles import repository as profiles_repository
from app.profiles import service as profiles_service

FEED = "sourcing:jobs"
LOOKBACK = timedelta(minutes=15)
# Every item carries its description, so a page is far smaller than the
# signal feed's; sourcing caps this endpoint at 100.
PAGE_SIZE = 100
# A run stops here and the next one carries on: bounds one run's work.
MAX_PAGES = 50


async def ingest(sessions: SessionFactory, client: SourcingJobsClient) -> list[UUID]:
    """The ids of postings seen for the first time."""
    async with sessions() as db:
        position = await feed_cursors.feed_position(db, name=FEED)
    since = position - LOOKBACK if position else None
    cursor: str | None = None
    new: list[UUID] = []
    for _ in range(MAX_PAGES):
        page = await client.page(limit=PAGE_SIZE, since=since, cursor=cursor)
        if not page.items:
            break
        async with sessions() as db:
            new += await repository.upsert(db, [_row(item) for item in page.items])
            newest = max(item.first_seen_at for item in page.items)
            await feed_cursors.advance_feed(db, name=FEED, to=newest)
            await db.commit()
        if len(page.items) < PAGE_SIZE or not page.next_cursor:
            break
        cursor, since = page.next_cursor, None
    return new


def _row(item: JobItem) -> dict[str, Any]:
    return {
        "job_id": item.job_id,
        "domain": item.domain,
        "provider": item.provider,
        "board_token": item.board_token,
        "external_id": item.external_id,
        "title": item.title,
        "url": item.url,
        "locations": list(item.locations),
        "workplace_type": item.workplace_type,
        "department": item.department,
        "employment_type": item.employment_type,
        "country": item.country,
        "posted_at": item.posted_at,
        "first_seen_at": item.first_seen_at,
        "last_seen_at": item.last_seen_at,
        "description": item.description,
        "technologies": sorted(skills.mentioned(item.description)),
    }


# The score below which a posting is not worth a place on the page. Set by
# measuring the stored postings against three real profiles on 2026-12-02:
# at 0.5 a Python/Django profile saw nothing while an infrastructure one
# saw 23, because the floor interacts with how common a person's skills
# are. At this floor the same three saw 15, 30 and 78.
FLOOR = 0.35
# One run reads at most this many stored postings, newest first.
CANDIDATE_CAP = 2000
WINDOW = timedelta(days=45)
MAX_NEAR_MISSES = 10


async def ranked(db: AsyncSession, body: OpportunityIn) -> OpportunityPage:
    """Every stored posting worth showing one person, best first, one per
    company. A read: nothing is written, not even the profile the caller
    sent, because a stored snapshot means opted into alerts.

    Postings the gates reject are left out, except those that failed a
    single gate and would otherwise have scored well: those come back
    separately with the reason (inroad-docs
    proposals/ats-opportunities-2026-12-02.md sections 5 and 8)."""
    profile = await _profile(db, body)
    now = await db_clock(db)
    postings = await repository.recent(db, since=now - WINDOW, limit=CANDIDATE_CAP)

    best: dict[str, tuple[Scored, Posting, Relevance, str | None]] = {}
    near: list[tuple[Scored, Posting, str]] = []
    passed = 0
    for posting in postings:
        facts = repository.facts_of(posting)
        gate = gates.check(facts, profile)
        if not gate.passed and not gate.near_miss:
            continue
        found = relevance_against(posting.technologies, profile.skills)
        scored = scoring.score(facts, profile, found, first_seen_at=posting.first_seen_at, now=now)
        if scored.value < FLOOR:
            continue
        if not gate.passed:
            near.append((scored, posting, gate.reasons[0]))
            continue
        passed += 1
        kept = best.get(posting.domain)
        if kept is None or _better(scored, kept[0]):
            best[posting.domain] = (scored, posting, found, gate.place)

    ordered = sorted(best.values(), key=lambda row: _rank(row[0]), reverse=True)[: body.limit]
    near.sort(key=lambda row: _rank(row[0]), reverse=True)
    return OpportunityPage(
        items=[_item(scored, posting, found, place) for scored, posting, found, place in ordered],
        near_misses=[
            NearMissOut(
                job_id=posting.job_id,
                domain=posting.domain,
                title=posting.title,
                url=posting.url,
                reason=reason,
            )
            for _, posting, reason in near[:MAX_NEAR_MISSES]
        ],
        considered=len(postings),
        passed_gates=passed,
    )


async def _profile(db: AsyncSession, body: OpportunityIn) -> ProfileSnapshot:
    """What the caller sent, else the stored snapshot. The page is open to
    everyone, so a user with neither is the caller's mistake, not a user
    who has not opted in."""
    if body.profile is not None:
        return profiles_service.snapshot_from(body.profile)
    row = await profiles_repository.get(db, user_id=body.user_id)
    if row is None:
        raise AppError(
            "profile_required",
            "Send the user's profile with the request",
            status_code=422,
        )
    return profiles_repository.snapshot_of(row)


def _rank(scored: Scored) -> tuple[bool, float]:
    """A posting whose technologies are known outranks every posting whose
    are not, however fresh the quiet one is."""
    return scored.stated, scored.value


def _better(candidate: Scored, kept: Scored) -> bool:
    return _rank(candidate) > _rank(kept)


def _item(scored: Scored, posting: Posting, found: Relevance, place: str | None) -> OpportunityOut:
    return OpportunityOut(
        job_id=posting.job_id,
        domain=posting.domain,
        provider=posting.provider,
        title=posting.title,
        url=posting.url,
        locations=list(posting.locations),
        country=posting.country,
        workplace_type=posting.workplace_type,
        employment_type=posting.employment_type,
        posted_at=posting.posted_at,
        first_seen_at=posting.first_seen_at,
        score=scored.value,
        relevance=RelevanceOut(
            matched=list(found.matched), missing=list(found.missing), stated=found.stated
        ),
        place=place,
    )
