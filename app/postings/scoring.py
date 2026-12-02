"""How well a posting that passed the gates suits one person, 0 to 1.
Pure: no database, no network.

The technologies the posting asks for carry the most weight; everything
else only moves a result a little
(inroad-docs proposals/ats-opportunities-2026-12-02.md section 6).

The score is taken over the signals the posting actually states and
normalised across those, so a posting that never names its workplace type
is not pushed down for staying quiet. Salary is shown where a posting
states it and never scored: nothing in the profile says what the person
wants to earn.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.matching.scoring import ProfileSnapshot
from app.postings.gates import PostingFacts
from app.postings.relevance import Relevance

SKILLS, RECENCY, WORKPLACE, SAVED = 0.6, 0.15, 0.15, 0.1
# Older than this adds nothing; newer scales between the two.
FRESH_DAYS = 45
# A posting naming one technology the person happens to have is weaker
# evidence than one naming eight and matching five, so the share is
# shrunk towards zero by a couple of notional unmet technologies: 1 of 1
# becomes 0.33, 5 of 5 becomes 0.71, 4 of 7 becomes 0.44.
SMOOTHING = 2
# A posting whose text names no technology cannot be rated on the signal
# that matters most. It keeps its score but is marked unstated, and the
# caller ranks those below everything it could assess rather than letting
# a quiet posting outrank a real partial match.


@dataclass(frozen=True)
class Scored:
    value: float
    # False when the posting named no technology, so the signal that
    # matters most could not be judged.
    stated: bool
    # How many signals the score was taken over, so a thin posting can
    # say so.
    signals: int


def score(
    posting: PostingFacts,
    profile: ProfileSnapshot,
    relevance: Relevance,
    *,
    first_seen_at: datetime,
    now: datetime,
) -> Scored:
    parts: list[tuple[float, float]] = [(RECENCY, _recency(first_seen_at, now))]

    wanted = len(relevance.matched) + len(relevance.missing)
    if wanted:
        parts.append((SKILLS, len(relevance.matched) / (wanted + SMOOTHING)))

    workplace = _workplace(posting.workplace_type, profile.work_preference)
    if workplace is not None:
        parts.append((WORKPLACE, workplace))

    total = sum(weight for weight, _ in parts)
    value = sum(weight * part for weight, part in parts) / total
    # A saved company is added on top, never part of the division: inside
    # it, every company the person has not saved would lose SAVED of its
    # score for no fault of its own.
    if posting.domain in profile.followed_domains:
        value += SAVED
    return Scored(round(min(max(value, 0.0), 1.0), 4), relevance.stated, len(parts))


def _recency(first_seen_at: datetime, now: datetime) -> float:
    days = (now - first_seen_at).days
    if days <= 0:
        return 1.0
    if days >= FRESH_DAYS:
        return 0.0
    return round(1.0 - days / FRESH_DAYS, 4)


def _workplace(workplace_type: str | None, preferences: frozenset[str]) -> float | None:
    """None when the posting does not say, so it is left out of the score
    rather than counted as a miss."""
    if workplace_type is None or not preferences:
        return None
    return 1.0 if workplace_type in preferences else 0.0
