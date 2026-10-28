"""Whether one opportunity is worth one user's attention, and why
(inroad-docs docs/architecture/opportunity-feed.md section 4). Pure: no
database, no network. This function is the one place a learned ranker
would replace; everything around it only needs a score and its reasons.

Precision over recall: a score is word overlap and rules, never a claim
that the role is right for the person, so a hiring match needs at least
half of one target role's words in the post, and every match carries the
reasons a person can check."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.matching.constants import HIRING, MatchKind

ROLE_FIT_MIN = 0.5
SCORE_MIN = 0.5
MAX_SKILLS_COUNTED = 3
MAX_SKILLS_SHOWN = 3
_ROLE_WEIGHT, _SKILL_WEIGHT, _MODE_WEIGHT = 0.6, 0.25, 0.15
_WORD = re.compile(r"[a-z0-9+#]+")
# Words that say nothing about which role it is.
_FILLER = frozenset({"and", "or", "of", "the", "a", "an", "to", "for", "in", "at", "with"})
_SIGNAL_LABELS = {
    "funding": "Funding",
    "acquisition": "Acquisition",
    "leadership_change": "Leadership change",
    HIRING: "Hiring",
    "expansion": "Expansion",
    "partnership": "Partnership",
    "product_launch": "Product launch",
    "layoff": "Layoff",
}


@dataclass(frozen=True)
class ProfileSnapshot:
    target_roles: tuple[str, ...]
    skills: tuple[str, ...]
    location: str | None
    work_preference: frozenset[str]
    followed_domains: frozenset[str]


@dataclass(frozen=True)
class OpportunityText:
    domain: str
    signal_type: str
    title: str
    excerpt: str | None


@dataclass(frozen=True)
class MatchScore:
    kind: MatchKind
    score: float
    reasons: tuple[str, ...]


def score(opportunity: OpportunityText, profile: ProfileSnapshot) -> MatchScore | None:
    """The match, or None when it is not worth showing."""
    if opportunity.domain in profile.followed_domains:
        label = _SIGNAL_LABELS.get(opportunity.signal_type, opportunity.signal_type)
        reasons: tuple[str, ...] = (f"A company you saved: {label.lower()}",)
        fit = _hiring_fit(opportunity, profile) if opportunity.signal_type == HIRING else None
        if fit is not None:
            reasons += fit.reasons
        return MatchScore(MatchKind.FOLLOWED_COMPANY, 1.0, reasons)
    if opportunity.signal_type != HIRING:
        return None
    return _hiring_fit(opportunity, profile)


def _hiring_fit(opportunity: OpportunityText, profile: ProfileSnapshot) -> MatchScore | None:
    text = " ".join(filter(None, (opportunity.title, opportunity.excerpt))).lower()
    words = set(_WORD.findall(text))
    remote_stated = "remote" in words
    # Someone who only wants remote work is never shown a post that does not say remote.
    if profile.work_preference == frozenset({"remote"}) and not remote_stated:
        return None

    role_fit, role = _best_role(words, profile.target_roles)
    if role is None or role_fit < ROLE_FIT_MIN:
        return None
    skills = _skills_mentioned(text, profile.skills)
    mode_reason = _work_mode(text, profile, remote_stated=remote_stated)

    value = (
        _ROLE_WEIGHT * role_fit
        + _SKILL_WEIGHT * min(len(skills), MAX_SKILLS_COUNTED) / MAX_SKILLS_COUNTED
        + _MODE_WEIGHT * (1.0 if mode_reason else 0.0)
    )
    if value < SCORE_MIN:
        return None
    reasons = [f"You target {role}"]
    if skills:
        reasons.append("Mentions " + ", ".join(skills[:MAX_SKILLS_SHOWN]))
    if mode_reason:
        reasons.append(mode_reason)
    return MatchScore(MatchKind.HIRING_FIT, round(min(value, 1.0), 4), tuple(reasons))


def _best_role(words: set[str], roles: tuple[str, ...]) -> tuple[float, str | None]:
    """The share of a target role's words found in the post, for the best role."""
    best, best_role = 0.0, None
    for role in roles:
        role_words = set(_WORD.findall(role.lower())) - _FILLER
        if not role_words:
            continue
        share = len(role_words & words) / len(role_words)
        if share > best:
            best, best_role = share, role
    return best, best_role


def _skills_mentioned(text: str, skills: tuple[str, ...]) -> list[str]:
    """Skills named in the post as whole words, in the user's own order and
    spelling. One-character skills ("C", "R") would match too much text."""
    found = []
    for skill in skills:
        name = skill.strip()
        if len(name) < 2:
            continue
        if re.search(rf"(?<![a-z0-9+#]){re.escape(name.lower())}(?![a-z0-9+#])", text):
            found.append(name)
    return found


def _work_mode(text: str, profile: ProfileSnapshot, *, remote_stated: bool) -> str | None:
    if remote_stated and "remote" in profile.work_preference:
        return "Remote"
    city = (profile.location or "").split(",")[0].strip()
    wants_in_person = profile.work_preference & {"onsite", "hybrid", "relocation"}
    if city and wants_in_person and len(city) > 1 and _names(text, city.lower()):
        return f"In {city}"
    return None


def _names(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None
