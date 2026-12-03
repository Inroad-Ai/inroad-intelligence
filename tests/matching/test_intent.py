"""How strongly a company's evidence says it is hiring (app/matching/intent.py).
Pure; dates are relative to a fixed day."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.matching.constants import HIRING
from app.matching.intent import (
    EXPANSION,
    FUNDING,
    LAYOFF,
    PRODUCT_LAUNCH,
    Evidence,
    intent,
)

TODAY = date(2026, 11, 14)


def ago(kind: str, days: int) -> Evidence:
    return Evidence(signal_type=kind, happened_on=TODAY - timedelta(days=days))


def test_no_evidence_is_no_intent():
    assert intent([], today=TODAY).value == 0


def test_the_order_set_by_the_owner_holds_for_fresh_evidence():
    values = [
        intent([ago(kind, 3)], today=TODAY).value
        for kind in (HIRING, FUNDING, EXPANSION, PRODUCT_LAUNCH)
    ]
    assert values == sorted(values, reverse=True)
    assert values[0] == pytest.approx(0.7)


@pytest.mark.parametrize(
    ("days", "value"),
    [(10, 0.6), (60, 0.48), (150, 0.3), (300, 0.15), (500, 0.06), (600, 0.0)],
)
def test_funding_fades_over_eighteen_months(days, value):
    assert intent([ago(FUNDING, days)], today=TODAY).value == pytest.approx(value)


def test_a_hiring_post_fades_out_after_forty_five_days():
    assert intent([ago(HIRING, 40)], today=TODAY).value == pytest.approx(0.42)
    assert intent([ago(HIRING, 46)], today=TODAY).value == 0


def test_different_kinds_add_up_and_the_same_kind_does_not():
    post = intent([ago(HIRING, 2)], today=TODAY).value
    two_posts = intent([ago(HIRING, 2), ago(HIRING, 5)], today=TODAY).value
    post_and_money = intent([ago(HIRING, 2), ago(FUNDING, 10)], today=TODAY).value
    assert two_posts == post
    assert post_and_money == pytest.approx(1 - 0.3 * 0.4)


def test_a_layoff_takes_away():
    assert intent([ago(FUNDING, 10), ago(LAYOFF, 20)], today=TODAY).value == pytest.approx(0.2)


def test_reasons_say_what_counted_and_when_strongest_first():
    found = intent([ago(FUNDING, 3), ago(HIRING, 20), ago("partnership", 1)], today=TODAY)
    assert found.reasons == ("Says it is hiring (2 weeks ago)", "Raised funding (this week)")
    assert found.reasons_besides(HIRING) == ("Raised funding (this week)",)
