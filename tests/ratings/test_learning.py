"""What ratings teach (app/ratings/learning.py): only patterns, never one
reaction, and never what the user also rated up."""

from __future__ import annotations

from app.ratings.constants import Level, Reason, Verdict
from app.ratings.learning import Learned, RatedRole, learn


def _down(*reasons: Reason, **facts) -> RatedRole:
    return RatedRole(Verdict.DOWN, frozenset(reasons), facts.pop("domain", "acme.com"), **facts)


def _up(**facts) -> RatedRole:
    return RatedRole(Verdict.UP, frozenset(), facts.pop("domain", "good.com"), **facts)


def test_one_rating_is_a_reaction_two_are_a_preference():
    once = learn([_down(Reason.WRONG_STACK, skills=frozenset({"PHP"}))])
    twice = learn([_down(Reason.WRONG_STACK, skills=frozenset({"PHP"}))] * 2)

    assert once.avoid_skills == ()
    assert twice.avoid_skills == (Learned("PHP", 2),)


def test_a_skill_also_rated_up_is_never_avoided():
    found = learn(
        [_down(Reason.WRONG_STACK, skills=frozenset({"Java", "PHP"}))] * 2
        + [_up(skills=frozenset({"Java"}))]
    )

    assert [item.value for item in found.avoid_skills] == ["PHP"]


def test_a_skill_is_only_avoided_for_the_stack_reason():
    found = learn([_down(Reason.WRONG_LOCATION, skills=frozenset({"PHP"}))] * 3)

    assert found.avoid_skills == ()


def test_location_reasons_teach_countries_and_workplaces():
    found = learn([_down(Reason.WRONG_LOCATION, country="AE", workplace="onsite")] * 2)

    assert found.avoid_countries == (Learned("AE", 2),)
    assert found.avoid_workplaces == (Learned("onsite", 2),)


def test_passing_on_a_company_avoids_it_at_once():
    found = learn([_down(Reason.NOT_THIS_COMPANY, domain="agency.com")])

    assert found.avoid_domains == ("agency.com",)


def test_seniority_shifts_only_on_a_clear_lean():
    senior = learn([_down(Reason.TOO_SENIOR, level=Level.STAFF)] * 2)
    mixed = learn([_down(Reason.TOO_SENIOR), _down(Reason.TOO_JUNIOR)] * 2)

    assert senior.level_shift == -1
    assert mixed.level_shift == 0


def test_roles_rated_up_twice_are_preferred_most_evidence_first():
    found = learn(
        [_up(family="backend", skills=frozenset({"Python"}))] * 3
        + [_up(family="frontend")] * 2
        + [_down(Reason.WRONG_ROLE, family="frontend")]
    )

    assert found.prefer_families == (Learned("backend", 3),)
    assert found.prefer_skills == (Learned("Python", 3),)
    assert (found.ratings, found.rated_down) == (6, 1)


def test_no_ratings_teach_nothing():
    found = learn([])

    assert (found.ratings, found.level_shift, found.avoid_skills) == (0, 0, ())
