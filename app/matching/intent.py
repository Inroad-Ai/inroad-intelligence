"""How strongly a company's recent public evidence says it is hiring
(inroad-docs proposals/hiring-intent-2026-11-07.md, section 5). Pure.

Each kind of evidence has a weight and fades with age. Within a kind only
the strongest item counts: two founder posts say no more than one. Across
kinds they combine (1 - product of what each leaves unsaid), so a funding
round and a founder post together outweigh either alone. A layoff
subtracts. The result is 0 to 1, with one reason per kind that counted."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from app.matching.constants import HIRING

FUNDING = "funding"
EXPANSION = "expansion"
PRODUCT_LAUNCH = "product_launch"
LAYOFF = "layoff"


@dataclass(frozen=True)
class Fade:
    """`weight` times the share of the first step whose age limit (in days)
    the evidence is within; nothing after the last step."""

    weight: float
    steps: tuple[tuple[int, float], ...]  # (age in days, share of weight kept until then)

    def at(self, age_days: int) -> float:
        if age_days < 0:
            age_days = 0
        for limit, share in self.steps:
            if age_days <= limit:
                return self.weight * share
        return 0.0


# Order set by the owner, 2026-11-07: what the company or founder says first,
# then recent funding and new roles on its own board. No weight is 1: every
# hiring alert is itself hiring evidence, and a weight of 1 would leave
# nothing for a funding round to add (a post alone 0.7, with fresh funding
# 0.88).
FADES: dict[str, Fade] = {
    HIRING: Fade(0.7, ((30, 1.0), (45, 0.6))),
    FUNDING: Fade(0.6, ((30, 1.0), (90, 0.8), (182, 0.5), (365, 0.25), (548, 0.1))),
    EXPANSION: Fade(0.35, ((90, 1.0),)),
    PRODUCT_LAUNCH: Fade(0.2, ((30, 1.0),)),
}
LAYOFF_FADE = Fade(0.4, ((180, 1.0),))
# Evidence older than this never counts (funding's last step).
MAX_AGE_DAYS = 548

_LABELS = {
    HIRING: "Says it is hiring",
    FUNDING: "Raised funding",
    EXPANSION: "Expanding",
    PRODUCT_LAUNCH: "Launched a product",
    LAYOFF: "Had layoffs",
}


@dataclass(frozen=True)
class Evidence:
    signal_type: str
    happened_on: date  # the event's date, else when it was published or seen


@dataclass(frozen=True)
class Intent:
    value: float
    parts: tuple[tuple[str, str], ...]  # (signal type, reason), strongest first

    @property
    def reasons(self) -> tuple[str, ...]:
        return tuple(reason for _, reason in self.parts)

    def reasons_besides(self, signal_type: str) -> tuple[str, ...]:
        return tuple(reason for kind, reason in self.parts if kind != signal_type)


NO_INTENT = Intent(0.0, ())


def intent(evidence: Iterable[Evidence], *, today: date) -> Intent:
    strongest: dict[str, tuple[float, Evidence]] = {}
    layoff = 0.0
    for item in evidence:
        age = (today - item.happened_on).days
        if item.signal_type == LAYOFF:
            layoff = max(layoff, LAYOFF_FADE.at(age))
            continue
        fade = FADES.get(item.signal_type)
        if fade is None:
            continue
        weight = fade.at(age)
        if weight > strongest.get(item.signal_type, (0.0, item))[0]:
            strongest[item.signal_type] = (weight, item)

    unsaid = 1.0
    for weight, _ in strongest.values():
        unsaid *= 1.0 - weight
    value = max(0.0, (1.0 - unsaid) - layoff)

    ordered = sorted(strongest.items(), key=lambda pair: -pair[1][0])
    parts = [(kind, _reason(kind, item, today)) for kind, (weight, item) in ordered if weight > 0]
    if layoff > 0:
        parts.append((LAYOFF, _LABELS[LAYOFF]))
    return Intent(round(min(value, 1.0), 4), tuple(parts))


def _reason(kind: str, item: Evidence, today: date) -> str:
    age = (today - item.happened_on).days
    if age < 7:
        when = "this week"
    elif age < 60:
        when = f"{age // 7} weeks ago"
    else:
        when = item.happened_on.strftime("%b %Y")
    return f"{_LABELS[kind]} ({when})"
