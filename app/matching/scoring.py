"""Whether one opportunity is worth one user's attention, and why
(inroad-docs docs/architecture/opportunity-feed.md section 4). Pure: no
database, no network. This function is the one place a learned ranker
would replace; everything around it only needs a score and its reasons.

Precision over recall: a hiring match needs at least half of one target
role's words in the post and must pass the rules in fit.py (the role's
family and stack, its level for the years worked, and where the person can
work), and every match carries the reasons a person can check."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.matching import fit
from app.matching.constants import HIRING, MatchKind
from app.matching.intent import Intent

ROLE_FIT_MIN = 0.5
SCORE_MIN = 0.5
MAX_SKILLS_COUNTED = 3
MAX_SKILLS_SHOWN = 3
_ROLE_WEIGHT, _SKILL_WEIGHT, _MODE_WEIGHT = 0.6, 0.25, 0.15
_WORD = re.compile(r"[a-z0-9+#]+")
# Words that say nothing about which role it is.
_FILLER = frozenset({"and", "or", "of", "the", "a", "an", "to", "for", "in", "at", "with"})
# Words every role shares: "Research Engineer" is not half of "Backend Engineer".
_HEAD_WORDS = frozenset(
    {
        "engineer",
        "developer",
        "analyst",
        "scientist",
        "designer",
        "manager",
        "architect",
        "programmer",
    }
)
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
    # Months actually worked, in years, computed by inroad-api.
    years_experience: float | None = None
    # ISO codes of places the user never wants roles in.
    excluded_countries: frozenset[str] = frozenset()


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


# A hiring alert ranks by how well the post fits the person, then by how
# strongly the company's evidence says it is hiring (a funded company first).
_FIT_SHARE, _INTENT_SHARE = 0.7, 0.3


def with_intent(match: MatchScore, intent: Intent) -> MatchScore:
    """The match ranked with its company's hiring intent, and that evidence
    added to its reasons. A saved company's match keeps its score."""
    value = match.score
    if match.kind is MatchKind.HIRING_FIT:
        value = round(min(_FIT_SHARE * match.score + _INTENT_SHARE * intent.value, 1.0), 4)
    # The match already is the hiring post; its other evidence is news.
    return MatchScore(match.kind, value, match.reasons + intent.reasons_besides(HIRING))


def _hiring_fit(opportunity: OpportunityText, profile: ProfileSnapshot) -> MatchScore | None:
    title = fit.role_text(opportunity.title)
    text = " ".join(filter(None, (title, opportunity.excerpt))).lower()
    # The role is read from the first line: a post's body names other teams.
    title_words = set(_WORD.findall(title.lower()))
    # "Backend Engineers" hires a "Backend Engineer".
    title_words |= {word[:-1] for word in title_words if word.endswith("s")}
    role_fit, role = _best_role(title_words, profile.target_roles)
    if role is None or role_fit < ROLE_FIT_MIN:
        return None
    if not fit.role_ok(title, profile.target_roles, profile.skills):
        return None
    if not fit.level_ok(title, profile.years_experience):
        return None
    where = fit.place(
        title, text, profile.location, profile.work_preference, profile.excluded_countries
    )
    if where is None:
        return None
    skills = _skills_mentioned(text, profile.skills)

    value = (
        _ROLE_WEIGHT * role_fit
        + _SKILL_WEIGHT * min(len(skills), MAX_SKILLS_COUNTED) / MAX_SKILLS_COUNTED
        + _MODE_WEIGHT * where.weight
    )
    if value < SCORE_MIN:
        return None
    reasons = [f"You target {role}"]
    if skills:
        reasons.append("Mentions " + ", ".join(skills[:MAX_SKILLS_SHOWN]))
    if where.reason:
        reasons.append(where.reason)
    return MatchScore(MatchKind.HIRING_FIT, round(min(value, 1.0), 4), tuple(reasons))


def _best_role(words: set[str], roles: tuple[str, ...]) -> tuple[float, str | None]:
    """The share of a target role's words found in the title, for the best
    role. A role matched only by words like "engineer" does not count."""
    best, best_role = 0.0, None
    for role in roles:
        role_words = set(_WORD.findall(role.lower())) - _FILLER
        if not role_words:
            continue
        found = role_words & words
        if not found - _HEAD_WORDS:
            continue
        share = len(found) / len(role_words)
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
