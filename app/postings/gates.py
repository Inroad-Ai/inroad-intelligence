"""Whether a posting is worth showing one person at all. Pure: no
database, no network.

Three gates, checked in order: the role family, where the work is, and the
level. A posting that fails one is rejected, and a posting that fails
exactly one is a near miss: close enough to show with the reason, so the
page can say why rather than show nothing
(inroad-docs proposals/ats-opportunities-2026-12-02.md section 5).

A gate whose field the posting never states passes. Silence is not a
rejection: workplace type is stated on 18% of postings and seniority on
65%, so rejecting on absence would throw away most of the data.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.matching import fit
from app.matching.countries import country_code, country_name
from app.matching.scoring import ProfileSnapshot

ROLE, PLACE, LEVEL = "role", "place", "level"


@dataclass(frozen=True)
class PostingFacts:
    """The fields a posting is judged on, free of the ORM row."""

    domain: str
    title: str
    locations: tuple[str, ...]
    country: str | None
    workplace_type: str | None
    description: str | None
    technologies: tuple[str, ...] = ()


@dataclass(frozen=True)
class Gates:
    failed: tuple[str, ...]
    # One line per failure, in the same order, for a near miss.
    reasons: tuple[str, ...]
    # Why the place works, when it does: shown beside a match.
    place: str | None

    @property
    def passed(self) -> bool:
        return not self.failed

    @property
    def near_miss(self) -> bool:
        return len(self.failed) == 1


def check(posting: PostingFacts, profile: ProfileSnapshot) -> Gates:
    failed: list[str] = []
    reasons: list[str] = []

    if not _role_ok(posting.title, profile.target_roles):
        failed.append(ROLE)
        reasons.append("A different kind of role from the ones you target")

    allowed, place_reason = _place(posting, profile)
    if not allowed:
        failed.append(PLACE)
        reasons.append(place_reason)

    if not fit.level_ok(posting.title, profile.years_experience):
        failed.append(LEVEL)
        reasons.append("Asks for a different level of experience")

    return Gates(tuple(failed), tuple(reasons), place_reason if allowed else None)


def _role_ok(title: str, target_roles: tuple[str, ...]) -> bool:
    """Families, not the share of a target role's words the alert path
    needs: "Backend Engineer" should reach "Staff Backend Engineer,
    Database Automation". A title naming no family it knows passes."""
    wanted = fit.families(" ".join(target_roles))
    if not wanted:
        return True
    named = fit.families(fit.role_text(title))
    return not named or bool(named & wanted)


def _place(posting: PostingFacts, profile: ProfileSnapshot) -> tuple[bool, str]:
    """Read from the `locations` and `country` columns, not the
    description: an ATS board states where the job is in fields, and the
    description is usually marketing copy that names no city."""
    where = "; ".join(posting.locations)
    named = fit.named_countries(where)
    if posting.country:
        named = named | {posting.country}

    if profile.excluded_countries and named and named <= profile.excluded_countries:
        return False, "Only in a country you ruled out"
    if not named and posting.workplace_type is None:
        return True, "Location not stated"

    preferences = profile.work_preference
    if not preferences:
        return True, _where(named)

    home = country_code(profile.location or "")
    remote = posting.workplace_type == "remote" or bool(fit.REMOTE.search(where))
    if remote and "remote" in preferences:
        if not named:
            return True, "Remote, region not stated"
        if home and home in named:
            return True, f"Remote, open to {country_name(home) or home}"
        if "relocation" in preferences:
            return True, f"Remote within {_countries(named)}, and you would relocate"
        return False, f"Remote, but only within {_countries(named)}"

    if preferences & {"onsite", "hybrid"} and home and home in named:
        return True, _where(named)
    if "relocation" in preferences:
        return True, f"{_where(named)}, and you would relocate"
    if not named:
        return True, "Location not stated"
    return False, f"Based in {_countries(named)}"


def _countries(codes: set[str]) -> str:
    return ", ".join(sorted(country_name(code) or code for code in codes))


def _where(codes: set[str]) -> str:
    return f"In {_countries(codes)}" if codes else "Location not stated"
