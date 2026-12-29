"""Tests for picking the best card for a single purchase of any kind."""
import pytest
from fastapi import HTTPException

from database import read_seed_file
from engine import rank_cards_for_purchase
from main import best_card_for_purchase
from models import Purchase, PurchaseCategory


@pytest.fixture(scope="module")
def cards():
    return read_seed_file()


def result_for(cards, name, category, amount=100, **options):
    results = rank_cards_for_purchase(cards, Purchase(category=category, amount=amount), **options)
    return next(r for r in results if r.card_name == name)


@pytest.mark.parametrize("category", list(PurchaseCategory))
def test_every_category_gives_a_ranked_answer(cards, category):
    results = rank_cards_for_purchase(cards, Purchase(category=category, amount=250))
    rewards = [r.reward for r in results]
    assert rewards == sorted(rewards, reverse=True)
    assert rewards[0] > 0


@pytest.mark.parametrize("name, category, rate", [
    ("Amex Platinum", "flights", 0.05),
    ("Amex Platinum", "hotels", 0.01),
    ("Amex Blue Cash Preferred", "grocery", 0.06),
    ("Amex Blue Cash Preferred", "online_grocery", 0.06),   # falls back to grocery
    ("Chase Sapphire Preferred", "online_grocery", 0.03),   # has its own rate
    ("Prime Visa", "amazon", 0.05),
    ("Amex Blue Cash Everyday", "amazon", 0.03),            # falls back to online retail
    ("Chase Freedom Unlimited", "drugstore", 0.03),
    ("Wells Fargo Active Cash", "catch_all", 0.02),
])
def test_rates_by_category(cards, name, category, rate):
    assert result_for(cards, name, category).rate == pytest.approx(rate)


def test_purchase_larger_than_the_cap_earns_a_blended_rate(cards):
    result = result_for(cards, "Amex Blue Cash Preferred", "grocery", amount=10000)
    assert result.reward == pytest.approx(6000 * 0.06 + 4000 * 0.01)
    assert "$6,000" in result.conditions[0]


def test_first_year_boosts_count_only_when_asked(cards):
    boa, miles = "Bank of America Customized Cash Rewards", "Discover it Miles"
    assert result_for(cards, boa, "online_retail").rate == pytest.approx(0.03)
    assert result_for(cards, boa, "online_retail", first_year=True).rate == pytest.approx(0.06)
    assert result_for(cards, miles, "dining").rate == pytest.approx(0.015)
    assert result_for(cards, miles, "dining", first_year=True).rate == pytest.approx(0.03)


def test_choice_cards_say_the_category_must_be_picked(cards):
    result = result_for(cards, "Bank of America Customized Cash Rewards", "drugstore")
    assert "picked the category" in result.conditions[0]
    assert result_for(cards, "Citi Double Cash", "drugstore").conditions == []


def test_required_membership_is_passed_along(cards):
    assert "Prime membership" in result_for(cards, "Prime Visa", "amazon").note


def test_only_owned_cards_are_compared(cards):
    owned = ["citi_double_cash", "amex_gold"]
    results = rank_cards_for_purchase(cards, Purchase(category="dining", amount=80, card_ids=owned))
    assert [r.card_id for r in results] == ["amex_gold", "citi_double_cash"]
    assert results[0].reward == pytest.approx(3.20)


@pytest.mark.parametrize("bad", [
    {"category": "yachts", "amount": 10},
    {"category": "dining", "amount": 0},
    {"category": "dining", "amount": float("inf")},
])
def test_invalid_purchases_are_rejected(bad):
    with pytest.raises(ValueError):
        Purchase(**bad)


def test_api_rejects_unknown_cards(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(HTTPException) as error:
        best_card_for_purchase(
            Purchase(category="gas", amount=40, card_ids=["not_a_card"]),
            include_business=False, first_year=False,
        )
    assert error.value.status_code == 422
