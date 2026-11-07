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
    assert match.reasons == ("You target Backend Engineer", "Remote, open to Germany")
    assert match.score == pytest.approx(0.6 + 0.15)


def test_skills_named_in_the_post_add_to_the_score_and_are_shown():
    match = score(
        post("Acme | Backend Engineer | Remote", "We use Python, Postgres and Kafka."), profile()
    )
    assert match is not None
    assert match.reasons[1] == "Mentions Python, Postgres"
    # A bare "Remote" may not be open to the person: half the work-mode weight.
    assert match.score == pytest.approx(0.6 + 0.25 * 2 / 3 + 0.075, abs=1e-4)  # stored at 4 dp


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
    assert match.reasons == (
        "A company you saved: hiring",
        "You target Backend Engineer",
        "Remote, region not stated",
    )


def test_other_signals_from_companies_the_user_has_not_saved_do_not_match():
    assert score(post("Acme raises $40M", signal_type="funding"), profile()) is None


# Hiring posts from Hacker News that were matched to a full-stack developer
# in Lahore with 3.6 years worked (2026-11-05) and should not have been.
LAHORE = {
    "target_roles": ("Software Engineer", "Backend Engineer", "Full Stack Engineer"),
    "skills": ("TypeScript", "React", "Node.js", "PostgreSQL", "Python"),
    "location": "Lahore, Punjab, Pakistan",
    "work_preference": frozenset({"remote", "onsite", "relocation"}),
    "years_experience": 3.6,
}


@pytest.mark.parametrize(
    "title",
    [
        "Flexibits | Android Software Engineer | Remote | Full-time https://flexibits.com/jobs",
        "SingleStore | Software Engineer, AI Platform | Full Time, Remote India",
        "Seeq | https://seeq.com | Staff/Principal Software Engineer (Full-Stack, AI, Backend, "
        "Platform) | REMOTE (Some crossover w/ PST required) | Full-time | $170k-$205k",
        "Paramark | Software Engineer (L4) | San Francisco HYBRID (3 days/wk) or REMOTE (US) "
        "| Full-time | $199K-$249K + equity",
        "Search Atlas | Product Engineer (Product Manager role, not a Full-stack role) | "
        "REMOTE (anywhere, EST hours) | Full-time contractor",
        "PrairieLearn (Remote US) — Full-Stack Software Engineer — TypeScript / "
        "Postgres / React / AI",
    ],
)
def test_posts_for_another_family_level_or_country_do_not_match(title):
    assert score(post(title), profile(**LAHORE)) is None


@pytest.mark.parametrize(
    ("title", "reason"),
    [
        ("Acme | Full Stack Engineer | REMOTE (Worldwide)", "Remote, open anywhere"),
        ("Acme | Backend Engineer | Remote, APAC", "Remote, open to Pakistan"),
        ("Acme | Senior Software Engineer | Remote (Pakistan, India)", "Remote, open to Pakistan"),
        ("Acme | Full-Stack Engineer | Onsite, Lahore", "In Lahore"),
        ("Acme | Backend Engineer | Berlin | VISA sponsorship", "Mentions visa or relocation"),
    ],
)
def test_posts_open_to_the_person_match_with_where_they_can_work(title, reason):
    match = score(post(title), profile(**LAHORE))
    assert match is not None and match.reasons[-1] == reason


def test_a_post_that_rules_out_sponsorship_is_not_a_relocation_match():
    title = "Acme | Backend Engineer | Berlin | No visa sponsorship"
    assert score(post(title), profile(**LAHORE)) is None


def test_a_post_that_names_another_stack_does_not_match():
    assert score(post("Acme | PHP Developer | Remote (Worldwide)"), profile(**LAHORE)) is None


def test_a_post_listing_several_roles_matches_when_one_fits():
    title = "Acme | Android Engineer, Backend Engineer | REMOTE (Worldwide)"
    assert score(post(title), profile(**LAHORE)) is not None


@pytest.mark.parametrize(
    ("title", "years", "fits"),
    [
        ("Acme | Staff Backend Engineer | Remote (Worldwide)", 8.0, True),
        ("Acme | Staff Backend Engineer | Remote (Worldwide)", None, False),
        ("Acme | Senior Backend Engineer | Remote (Worldwide)", 2.0, False),
        ("Acme | Senior Backend Engineer | Remote (Worldwide)", None, True),
        ("Acme | Junior Backend Engineer | Remote (Worldwide)", 5.0, False),
    ],
)
def test_the_level_must_fit_the_years_worked(title, years, fits):
    match = score(post(title), profile(**{**LAHORE, "years_experience": years}))
    assert (match is not None) is fits


def test_latin_america_is_a_region_not_the_united_states():
    match = score(post("Acme | Backend Engineer | Remote (Latin America)"), profile(**LAHORE))
    assert match is None


@pytest.mark.parametrize(
    "title",
    [
        "Tether | AI Harness Engineer | REMOTE (Worldwide) | Full-time",
        "Flow Traders | Research Engineer | Hong Kong | Full Time | Visa | Relocation",
    ],
)
def test_sharing_only_a_word_like_engineer_is_not_a_role_match(title):
    assert score(post(title), profile(**LAHORE)) is None


def test_the_role_is_read_from_the_first_line_not_the_body():
    body = "Our full stack team ships the dashboard."
    title = "Acme | Research Engineer | REMOTE (Worldwide)"
    assert score(post(title, body), profile(**LAHORE)) is None


def test_full_time_is_not_part_of_full_stack():
    title = "Acme | Research Engineer | REMOTE (Worldwide) | Full-time"
    assert score(post(title), profile(**LAHORE)) is None


def test_a_post_hiring_at_several_levels_fits_when_one_does():
    title = "Acme | Backend Engineers (Senior, Staff, Principal) | REMOTE (Worldwide)"
    assert score(post(title), profile(**LAHORE)) is not None
    staff_only = "Acme | Staff/Principal Backend Engineer | REMOTE (Worldwide)"
    assert score(post(staff_only), profile(**LAHORE)) is None


@pytest.mark.parametrize(
    ("title", "fits"),
    [
        ("Acme | Backend Engineer | Bengaluru | VISA sponsorship", False),
        ("Acme | Backend Engineer | Remote (India) | Visa", False),
        ("Acme | Backend Engineer | Remote (APAC)", True),
        ("Acme | Backend Engineer | Bengaluru or Berlin | VISA sponsorship", True),
    ],
)
def test_a_post_naming_only_places_left_out_does_not_match(title, fits):
    away = profile(**LAHORE, excluded_countries=frozenset({"IN"}))
    assert (score(post(title), away) is not None) is fits
