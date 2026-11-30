"""How well one matched opportunity suits one user, and why. Pure: no
database, no network. Deterministic rules on top of matching/scoring.py: the
profile's fit, the user's learned preferences and how fresh the signal is.

Learned avoids (each rests on at least MIN_EVIDENCE ratings) hide a result;
everything else only moves it up or down."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.matching import fit
from app.matching import scoring as match_scoring
from app.matching.constants import HIRING
from app.matching.scoring import OpportunityText, ProfileSnapshot
from app.ratings.learning import Preferences

# Weakest real fit (matcher floor 0.5) scores 0.3; the best partial fit stays under it.
_RECENCY_MAX, _FIT_SHARE = 0.1, 0.6
_RECENCY_DAYS = 90
_PREFER_FAMILY, _PREFER_SKILL, _MAX_PREFER_SKILLS = 0.1, 0.05, 2
_SKILL_ONLY, _MAX_SKILLS = 0.05, 3
_PARTIAL_SKILLS, _PARTIAL_SKILL, _PARTIAL_ROLE = 2, 0.04, 0.07
_LEVEL_PENALTY = 0.15
_SENIOR = re.compile(r"\b(senior|sr\.?|lead|staff|principal|head of|director)\b", re.I)
_JUNIOR = re.compile(r"\b(junior|jr\.?|intern|internship|graduate|entry[- ]level)\b", re.I)


@dataclass(frozen=True)
class QueryScore:
    score: float
    reasons: tuple[str, ...]


def score(
    opportunity: OpportunityText,
    *,
    age_days: int,
    profile: ProfileSnapshot | None,
    preferences: Preferences,
) -> QueryScore | None:
    """The score and reasons, or None when a learned avoid hides it."""
    title = fit.role_text(opportunity.title)
    text = " ".join(filter(None, (title, opportunity.excerpt)))
    if _avoided(opportunity, title, text, profile, preferences):
        return None

    value = _RECENCY_MAX * max(0.0, 1 - max(age_days, 0) / _RECENCY_DAYS)
    reasons: list[str] = []
    if profile is not None:
        match = match_scoring.score(opportunity, profile)
        if match is not None:
            value += _FIT_SHARE * match.score
            reasons.extend(match.reasons)
        elif opportunity.signal_type != HIRING:
            skills = match_scoring._skills_mentioned(text.lower(), profile.skills)
            if skills:
                value += _SKILL_ONLY * min(len(skills), _MAX_SKILLS)
                reasons.append("Mentions " + ", ".join(skills[:_MAX_SKILLS]))
        else:
            value, reasons = _partial_fit(value, reasons, title, text, profile)

    value, reasons = _preferred(value, reasons, title, text, preferences)
    if opportunity.signal_type == HIRING:
        value, reasons = _level(value, reasons, title, preferences.level_shift)
    return QueryScore(round(min(max(value, 0.0), 1.0), 4), tuple(reasons))


def _partial_fit(
    value: float, reasons: list[str], title: str, text: str, profile: ProfileSnapshot
) -> tuple[float, list[str]]:
    """A hiring post the matcher rejects (place, level) still ranks by what
    it shares with the profile. Capped below the weakest real fit."""
    skills = match_scoring._skills_mentioned(text.lower(), profile.skills)[:_PARTIAL_SKILLS]
    if skills:
        value += _PARTIAL_SKILL * len(skills)
        reasons.append("Mentions " + ", ".join(skills))
    if fit.families(title) & fit.families(" ".join(profile.target_roles)):
        value += _PARTIAL_ROLE
        reasons.append("Same kind of role as you target")
    return value, reasons


def _avoided(
    opportunity: OpportunityText,
    title: str,
    text: str,
    profile: ProfileSnapshot | None,
    preferences: Preferences,
) -> bool:
    if opportunity.domain in preferences.avoid_domains:
        return True
    left_out = {item.value for item in preferences.avoid_countries}
    if profile is not None:
        left_out |= profile.excluded_countries
    named = fit.named_countries(title)
    if left_out and named and named <= left_out:
        return True
    if any(item.value == "remote" for item in preferences.avoid_workplaces) and fit.REMOTE.search(
        title
    ):
        return True
    if fit.families(title) & {item.value for item in preferences.avoid_families}:
        return True
    known = {skill.lower() for skill in profile.skills} if profile else set()
    avoid_skills = tuple(
        item.value for item in preferences.avoid_skills if item.value.lower() not in known
    )
    return bool(match_scoring._skills_mentioned(text.lower(), avoid_skills))


def _preferred(
    value: float, reasons: list[str], title: str, text: str, preferences: Preferences
) -> tuple[float, list[str]]:
    families = fit.families(title)
    for item in preferences.prefer_families:
        if item.value in families:
            value += _PREFER_FAMILY
            reasons.append(f"You liked {item.value} roles ({item.evidence} ratings)")
            break
    liked = [item for item in preferences.prefer_skills][:]
    named = match_scoring._skills_mentioned(text.lower(), tuple(i.value for i in liked))
    for skill in named[:_MAX_PREFER_SKILLS]:
        value += _PREFER_SKILL
        reasons.append(f"You liked {skill} roles")
    return value, reasons


def _level(value: float, reasons: list[str], title: str, shift: int) -> tuple[float, list[str]]:
    if shift == -1 and _SENIOR.search(title):
        return value - _LEVEL_PENALTY, [*reasons, "Senior role, you tend to pass on those"]
    if shift == 1 and _JUNIOR.search(title):
        return value - _LEVEL_PENALTY, [*reasons, "Junior role, you tend to pass on those"]
    return value, reasons
