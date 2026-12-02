"""The technologies a posting names, and how they line up with a user's
skills (app/postings/skills.py, app/postings/relevance.py). Pure, no
database."""

from __future__ import annotations

from app.postings.relevance import relevance
from app.postings.skills import canonical, mentioned

STACK = "We run Python and Django on PostgreSQL, deployed with Docker."


def test_aliases_resolve_to_one_name():
    assert mentioned("We use Golang, k8s and postgres") == {"Go", "Kubernetes", "PostgreSQL"}


def test_a_longer_word_is_not_a_technology():
    assert mentioned("Strong JavaScript background") == {"JavaScript"}
    assert "Java" not in mentioned("Strong JavaScript background")


def test_an_english_word_alone_is_not_a_technology():
    assert mentioned("You will go to conferences and help the team go further") == set()


def test_the_same_word_counts_beside_another_technology():
    assert mentioned("Backend languages: Go, Python and Rust") == {"Go", "Python", "Rust"}


def test_nothing_is_found_in_an_empty_posting():
    assert mentioned(None) == set()
    assert mentioned("") == set()


def test_a_users_own_skill_maps_to_the_vocabulary():
    assert canonical("postgres") == "PostgreSQL"
    assert canonical("  Python ") == "Python"
    assert canonical("stakeholder management") is None


def test_matched_and_missing_split_what_the_posting_wants():
    found = relevance(STACK, ["Python", "Django"])

    assert found.stated is True
    assert found.matched == ("Django", "Python")
    assert found.missing == ("Docker", "PostgreSQL")
    assert found.share == 0.5


def test_a_posting_with_no_technologies_claims_nothing():
    found = relevance("We are looking for a thoughtful engineer.", ["Python"])

    assert found.stated is False
    assert found.matched == ()
    assert found.missing == ()
    assert found.share is None


def test_a_posting_with_no_text_at_all_claims_nothing():
    assert relevance(None, ["Python"]).stated is False


def test_a_skill_the_vocabulary_does_not_know_changes_nothing():
    with_extra = relevance(STACK, ["Python", "Django", "stakeholder management"])
    without = relevance(STACK, ["Python", "Django"])

    assert with_extra == without


def test_a_user_with_none_of_the_stack_still_gets_the_list():
    found = relevance(STACK, ["Kotlin"])

    assert found.matched == ()
    assert found.missing == ("Django", "Docker", "PostgreSQL", "Python")
    assert found.share == 0.0
