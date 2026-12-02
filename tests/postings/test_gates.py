"""The gates a posting must pass before it is scored for someone
(app/postings/gates.py). Pure, no database."""

from __future__ import annotations

from app.matching.scoring import ProfileSnapshot
from app.postings.gates import LEVEL, PLACE, ROLE, Gates, PostingFacts, check


def posting(title="Senior Backend Engineer", locations=(), country=None, workplace=None, text=""):  # type: ignore[no-untyped-def]
    return PostingFacts(
        domain="acme.com",
        title=title,
        locations=tuple(locations),
        country=country,
        workplace_type=workplace,
        description=text,
    )


def person(
    roles=("Backend Engineer",),
    years=5.0,
    location="Lahore, Pakistan",
    prefs=("remote",),
    excluded=(),
):  # type: ignore[no-untyped-def]
    return ProfileSnapshot(
        target_roles=tuple(roles),
        skills=("Python",),
        location=location,
        work_preference=frozenset(prefs),
        followed_domains=frozenset(),
        years_experience=years,
        excluded_countries=frozenset(excluded),
    )


def test_a_role_in_the_same_family_passes():
    found = check(posting("Staff Backend Engineer, Database Automation"), person(years=8.0))

    assert ROLE not in found.failed


def test_a_role_in_another_family_is_rejected():
    found = check(posting("Senior Frontend Engineer"), person())

    assert ROLE in found.failed


def test_a_title_naming_no_family_passes():
    found = check(posting("Member of Technical Staff"), person())

    assert ROLE not in found.failed


def test_remote_open_to_the_persons_country_passes():
    found = check(posting(locations=("Remote, Pakistan", "Remote, India"), country="PK"), person())

    assert found.passed
    assert found.place is not None and "Remote" in found.place


def test_remote_restricted_to_other_countries_is_rejected():
    found = check(posting(locations=("Remote, United States",), country="US"), person())

    assert found.failed == (PLACE,)
    assert "only within" in found.reasons[0]


def test_being_open_to_relocation_passes_a_restricted_remote_role():
    found = check(
        posting(locations=("Remote, United States",), country="US"),
        person(prefs=("remote", "relocation")),
    )

    assert found.passed


def test_an_excluded_country_is_rejected_even_when_open_to_relocation():
    found = check(
        posting(locations=("Berlin, Germany",), country="DE"),
        person(prefs=("remote", "relocation"), excluded=("DE",)),
    )

    assert PLACE in found.failed
    assert found.reasons[0] == "Only in a country you ruled out"


def test_a_posting_that_states_no_place_passes():
    found = check(posting(), person())

    assert found.passed
    assert found.place == "Location not stated"


def test_onsite_in_the_persons_own_country_passes():
    found = check(
        posting(locations=("Lahore, Pakistan",), country="PK", workplace="onsite"),
        person(prefs=("onsite",)),
    )

    assert found.passed


def test_a_level_beyond_the_persons_years_is_rejected():
    found = check(posting("Staff Backend Engineer"), person(years=2.0))

    assert LEVEL in found.failed


def test_a_posting_failing_one_gate_is_a_near_miss():
    found = check(posting(locations=("Remote, United States",), country="US"), person())

    assert found.near_miss is True
    assert found.passed is False


def test_a_posting_failing_two_gates_is_not_a_near_miss():
    found = check(
        posting("Staff Frontend Engineer", locations=("Remote, United States",), country="US"),
        person(years=2.0),
    )

    assert found.near_miss is False
    assert len(found.failed) >= 2


def test_nothing_failed_means_passed():
    assert Gates((), (), "In Pakistan").passed is True
