"""What a user's ratings say they want, as plain, countable rules. Pure: no
database, no network. Deterministic on purpose: every learned preference
names how many ratings it rests on, so the user can see why and reset it.

A pattern becomes a preference only with MIN_EVIDENCE ratings agreeing and
none contradicting it (a skill the user also rated up is never avoided)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from app.ratings.constants import MIN_EVIDENCE, Level, Reason, Verdict


@dataclass(frozen=True)
class RatedRole:
    """A rating with the facts of what was rated: no profile, no person."""

    verdict: Verdict
    reasons: frozenset[Reason]
    domain: str
    family: str | None = None
    skills: frozenset[str] = frozenset()
    country: str | None = None
    workplace: str | None = None
    level: Level | None = None


@dataclass(frozen=True)
class Learned:
    """One preference and the number of ratings behind it."""

    value: str
    evidence: int


@dataclass(frozen=True)
class Preferences:
    avoid_domains: tuple[str, ...] = ()
    avoid_skills: tuple[Learned, ...] = ()
    avoid_families: tuple[Learned, ...] = ()
    avoid_countries: tuple[Learned, ...] = ()
    avoid_workplaces: tuple[Learned, ...] = ()
    prefer_families: tuple[Learned, ...] = ()
    prefer_skills: tuple[Learned, ...] = ()
    # -1: show fewer senior roles; 1: show fewer junior roles; 0: no shift.
    level_shift: int = 0
    ratings: int = 0
    rated_down: int = 0


def learn(ratings: Iterable[RatedRole]) -> Preferences:
    rated = list(ratings)
    ups = [r for r in rated if r.verdict is Verdict.UP]
    downs = [r for r in rated if r.verdict is Verdict.DOWN]

    def avoided(reason: Reason, values: Callable[[RatedRole], Iterable[str]]):
        liked = {v for r in ups for v in values(r)}
        counts = Counter(v for r in downs if reason in r.reasons for v in values(r))
        return _patterns(counts, exclude=liked)

    def preferred(values: Callable[[RatedRole], Iterable[str]]):
        disliked = {v for r in downs for v in values(r)}
        return _patterns(Counter(v for r in ups for v in values(r)), exclude=disliked)

    too_senior = sum(1 for r in downs if Reason.TOO_SENIOR in r.reasons)
    too_junior = sum(1 for r in downs if Reason.TOO_JUNIOR in r.reasons)
    return Preferences(
        avoid_domains=tuple(
            sorted({r.domain for r in downs if Reason.NOT_THIS_COMPANY in r.reasons})
        ),
        avoid_skills=avoided(Reason.WRONG_STACK, lambda r: r.skills),
        avoid_families=avoided(Reason.WRONG_ROLE, lambda r: _one(r.family)),
        avoid_countries=avoided(Reason.WRONG_LOCATION, lambda r: _one(r.country)),
        avoid_workplaces=avoided(Reason.WRONG_LOCATION, lambda r: _one(r.workplace)),
        prefer_families=preferred(lambda r: _one(r.family)),
        prefer_skills=preferred(lambda r: r.skills),
        level_shift=_level_shift(too_senior, too_junior),
        ratings=len(rated),
        rated_down=len(downs),
    )


def _patterns(counts: Counter[str], *, exclude: set[str]) -> tuple[Learned, ...]:
    """Most evidence first, then by name, so the order is stable."""
    found = [
        Learned(value, count)
        for value, count in counts.items()
        if count >= MIN_EVIDENCE and value not in exclude
    ]
    return tuple(sorted(found, key=lambda item: (-item.evidence, item.value)))


def _level_shift(too_senior: int, too_junior: int) -> int:
    if too_senior - too_junior >= MIN_EVIDENCE:
        return -1
    if too_junior - too_senior >= MIN_EVIDENCE:
        return 1
    return 0


def _one(value: str | None) -> tuple[str, ...]:
    return (value,) if value else ()
