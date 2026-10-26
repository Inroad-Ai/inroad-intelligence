"""The match rules (app/domain/scoring.py). Pure; every post is synthetic."""

from __future__ import annotations

from typing import Any

import pytest

from app.matching.constants import HIRING, MatchKind
from app.matching.scoring import OpportunityText, ProfileSnapshot, score


def profile(**overrides: Any) -> ProfileSnapshot:
    values: dict[str, Any] = {
        "target_roles": ("Backend Engineer",),
        "skills": ("Python", "Postgres"),
        "location": "Berlin, Germany",
        "work_preference": frozenset({"remote"}),
        "followed_domains": frozenset(),
    }
    values.update(overrides)
    return ProfileSnapshot(**values)


def post(title: str, excerpt: str | None = None, **overrides: Any) -> OpportunityText:
    values: dict[str, Any] = {
        "domain": "acme.com",
        "signal_type": HIRING,
        "title": title,
        "excerpt": excerpt,
    }
    values.update(overrides)
    return OpportunityText(**values)


def test_a_hiring_post_for_a_target_role_matches_with_its_reasons():
    match = score(post("Acme | Senior Backend Engineer | Remote (EU)"), profile())
    assert match is not None
    assert match.kind is MatchKind.HIRING_FIT
    assert match.reasons == ("You target Backend Engineer", "Remote")
    assert match.score == pytest.approx(0.6 + 0.15)


def test_skills_named_in_the_post_add_to_the_score_and_are_shown():
    match = score(
        post("Acme | Backend Engineer | Remote", "We use Python, Postgres and Kafka."), profile()
    )
    assert match is not None
    assert match.reasons[1] == "Mentions Python, Postgres"
    assert match.score == pytest.approx(0.6 + 0.25 * 2 / 3 + 0.15, abs=1e-4)  # stored at 4 dp


def test_half_a_role_needs_other_evidence_to_reach_the_threshold():
    roles = ("Backend Developer",)  # "backend" found, "developer" not: fit 0.5
    weak = score(post("Acme | Backend Engineer | Onsite"), profile(target_roles=roles))
    assert weak is None  # 0.3 is below the threshold
    strong = score(
        post("Acme | Backend Engineer | Remote", "Python, Postgres, Go"),
        profile(target_roles=roles, skills=("Python", "Postgres", "Go")),
    )
    assert strong is not None and strong.score >= 0.5


@pytest.mark.parametrize(
    ("roles", "title"),
    [
        (("Senior Data Scientist",), "Acme | Data Engineer | Remote"),  # 1 of 3 words
        (("Product Designer",), "Acme | Backend Engineer | Remote"),
        ((), "Acme | Backend Engineer | Remote"),
    ],
)
def test_a_post_for_another_role_does_not_match(roles, title):
    assert score(post(title), profile(target_roles=roles)) is None


def test_filler_words_do_not_count_as_role_words():
    match = score(
        post("Acme | Head Engineering | Remote"),
        profile(target_roles=("Head of Engineering",)),
    )
    assert match is not None and match.reasons[0] == "You target Head of Engineering"


def test_someone_who_only_wants_remote_never_sees_an_onsite_post():
    assert score(post("Acme | Backend Engineer | Onsite in Berlin"), profile()) is None


def test_a_post_in_the_users_city_counts_for_in_person_work():
    match = score(
        post("Acme | Backend Engineer | Berlin"),
        profile(work_preference=frozenset({"onsite", "hybrid"})),
    )
    assert match is not None and match.reasons[-1] == "In Berlin"


@pytest.mark.parametrize(
    ("skill", "text", "found"),
    [
        ("Java", "We write JavaScript", False),
        ("C", "C and C++ shop", False),  # one character: too ambiguous to count
        ("C++", "C and C++ shop", True),
        ("Node.js", "Node.js services", True),
    ],
)
def test_skills_match_as_whole_words_only(skill, text, found):
    match = score(
        post("Acme | Backend Engineer | Remote", text),
        profile(skills=(skill,)),
    )
    assert match is not None
    assert (len(match.reasons) == 3) is found


def test_any_signal_from_a_saved_company_matches():
    funding = post("Acme raises $40M Series B", signal_type="funding")
    match = score(funding, profile(followed_domains=frozenset({"acme.com"})))
    assert match is not None
    assert (match.kind, match.score, match.reasons) == (
        MatchKind.FOLLOWED_COMPANY,
        1.0,
        ("A company you saved: funding",),
    )


def test_a_saved_companys_hiring_post_also_says_why_it_fits():
    match = score(
        post("Acme | Backend Engineer | Remote"),
        profile(followed_domains=frozenset({"acme.com"})),
    )
    assert match is not None
    assert match.reasons == ("A company you saved: hiring", "You target Backend Engineer", "Remote")


def test_other_signals_from_companies_the_user_has_not_saved_do_not_match():
    assert score(post("Acme raises $40M", signal_type="funding"), profile()) is None
