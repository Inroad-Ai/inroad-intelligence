"""How a posting that passed the gates is scored for someone
(app/postings/scoring.py). Pure, no database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.matching.scoring import ProfileSnapshot
from app.postings.gates import PostingFacts
from app.postings.relevance import Relevance, relevance
from app.postings.scoring import score

NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)
STACK = "We run Python, Django, PostgreSQL, Docker, Kubernetes, Terraform and Go."


def posting(domain="acme.com", workplace=None):  # type: ignore[no-untyped-def]
    return PostingFacts(
        domain=domain,
        title="Senior Backend Engineer",
        locations=(),
        country=None,
        workplace_type=workplace,
        description=STACK,
    )


def person(skills=("Python", "Django"), prefs=("remote",), saved=()):  # type: ignore[no-untyped-def]
    return ProfileSnapshot(
        target_roles=("Backend Engineer",),
        skills=tuple(skills),
        location="Lahore, Pakistan",
        work_preference=frozenset(prefs),
        followed_domains=frozenset(saved),
        years_experience=5.0,
        excluded_countries=frozenset(),
    )


def at(days: int) -> datetime:
    return NOW - timedelta(days=days)


def test_more_matched_technologies_scores_higher():
    few = score(posting(), person(), relevance(STACK, ["Python"]), first_seen_at=at(1), now=NOW)
    many = score(
        posting(),
        person(),
        relevance(STACK, ["Python", "Django", "PostgreSQL", "Docker"]),
        first_seen_at=at(1),
        now=NOW,
    )

    assert many.value > few.value


def test_a_thin_posting_does_not_beat_a_rich_one():
    one_of_one = score(
        posting(), person(), Relevance(("Python",), (), True), first_seen_at=at(1), now=NOW
    )
    five_of_five = score(
        posting(),
        person(),
        Relevance(("AWS", "Go", "Kubernetes", "Python", "Terraform"), (), True),
        first_seen_at=at(1),
        now=NOW,
    )

    assert five_of_five.value > one_of_one.value


def test_a_posting_naming_no_technology_is_marked_unstated():
    found = score(
        posting(),
        person(),
        relevance("A thoughtful engineer.", ["Python"]),
        first_seen_at=at(1),
        now=NOW,
    )

    assert found.stated is False


def test_a_newer_posting_scores_higher_than_an_older_one():
    fresh = score(posting(), person(), relevance(STACK, ["Python"]), first_seen_at=at(1), now=NOW)
    stale = score(posting(), person(), relevance(STACK, ["Python"]), first_seen_at=at(40), now=NOW)

    assert fresh.value > stale.value


def test_a_saved_company_is_a_bonus_not_a_penalty_for_everyone_else():
    other = score(posting(), person(), relevance(STACK, ["Python"]), first_seen_at=at(1), now=NOW)
    saved = score(
        posting(),
        person(saved=["acme.com"]),
        relevance(STACK, ["Python"]),
        first_seen_at=at(1),
        now=NOW,
    )

    assert saved.value > other.value
    assert other.signals == saved.signals  # the bonus is outside the division


def test_silence_about_the_workplace_beats_a_stated_mismatch():
    quiet = score(posting(), person(), relevance(STACK, ["Python"]), first_seen_at=at(1), now=NOW)
    mismatch = score(
        posting(workplace="onsite"),
        person(),
        relevance(STACK, ["Python"]),
        first_seen_at=at(1),
        now=NOW,
    )

    # Not stated is left out of the division; a stated miss is counted.
    assert quiet.signals < mismatch.signals
    assert quiet.value > mismatch.value


def test_a_workplace_the_person_does_not_want_scores_down():
    wanted = score(
        posting(workplace="remote"),
        person(),
        relevance(STACK, ["Python"]),
        first_seen_at=at(1),
        now=NOW,
    )
    unwanted = score(
        posting(workplace="onsite"),
        person(),
        relevance(STACK, ["Python"]),
        first_seen_at=at(1),
        now=NOW,
    )

    assert wanted.value > unwanted.value


def test_the_score_stays_within_range():
    found = score(
        posting(),
        person(
            skills=["Python", "Django", "PostgreSQL", "Docker", "Kubernetes", "Terraform", "Go"],
            saved=["acme.com"],
        ),
        relevance(
            STACK, ["Python", "Django", "PostgreSQL", "Docker", "Kubernetes", "Terraform", "Go"]
        ),
        first_seen_at=at(0),
        now=NOW,
    )

    assert 0.0 <= found.value <= 1.0
